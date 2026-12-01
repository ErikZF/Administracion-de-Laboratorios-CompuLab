"""Unit tests for CU-09: Reserve Machine & No-Show Release (postconditions & extensions)."""

from datetime import date, datetime, time, timedelta
from decimal import Decimal
import unittest

from compulab.application.dtos import ReserveMachineCommand
from compulab.application.use_cases import (
    ReleaseNoShowReservationsUseCase,
    ReserveMachineUseCase,
)
from compulab.domain.entities import Laboratory, Machine, Shift
from compulab.domain.exceptions import (
    InvariantViolationError,
    LabClosedError,
    MachineUnavailableError,
    OverlapError,
    ReservationLimitError,
)
from compulab.domain.ports import StudentProfile
from compulab.domain.value_objects import (
    MachineStatus,
    ReservationStatus,
    ShiftStatus,
    TimeSlot,
)
from compulab.infrastructure.directory import FakeIdentityDirectory
from compulab.infrastructure.fake_clock import FakeClock
from compulab.infrastructure.in_memory_repos import (
    InMemoryLaboratoryRepository,
    InMemoryMachineRepository,
    InMemoryReservationRepository,
    InMemoryShiftRepository,
)
from compulab.infrastructure.notifications import SpyNotificationAdapter


class ReserveMachineUseCaseTests(unittest.TestCase):
    """Tests covering all CU-09 postconditions (POS-1..3) and extensions (EXT-1..7)."""

    def setUp(self) -> None:
        self.lab_repo = InMemoryLaboratoryRepository()
        self.machine_repo = InMemoryMachineRepository()
        self.shift_repo = InMemoryShiftRepository()
        self.reservation_repo = InMemoryReservationRepository()
        self.notifier = SpyNotificationAdapter()

        self.monday = date(2026, 10, 5)
        self.tuesday = date(2026, 10, 6)
        self.wednesday = date(2026, 10, 7)
        self.thursday = date(2026, 10, 8)
        self.clock = FakeClock(datetime(2026, 10, 5, 7, 30))

        self.directory = FakeIdentityDirectory(
            [
                StudentProfile("STU-1", "Maria Perez", "mperez@uni.ac.cr", active=True),
                StudentProfile("STU-2", "Juan Castro", "jcastro@uni.ac.cr", active=True),
            ]
        )

        self.lab_repo.save(Laboratory("LAB-1", "Lab Alpha", "Cartago", 15))
        self.lab_repo.save(Laboratory("LAB-2", "Lab Beta", "San Jose", 10))

        self.machine_repo.save(Machine("M-1", "LAB-1", "PC-01", MachineStatus.IN_SERVICE))
        self.machine_repo.save(Machine("M-2", "LAB-1", "PC-02", MachineStatus.IN_SERVICE))
        self.machine_repo.save(Machine("M-OOS", "LAB-1", "PC-03", MachineStatus.OUT_OF_SERVICE))
        self.machine_repo.save(Machine("M-OTHER", "LAB-2", "PC-99", MachineStatus.IN_SERVICE))

        # Covering shifts on Mon, Tue, Wed, Thu from 08:00 to 16:00 in LAB-1
        for idx, day in enumerate((self.monday, self.tuesday, self.wednesday, self.thursday), start=1):
            self.shift_repo.save(
                Shift(
                    shift_id=f"SH-{idx}",
                    lab_id="LAB-1",
                    assistant_id="AST-1",
                    slot=TimeSlot(day, time(8, 0), time(16, 0)),
                    status=ShiftStatus.SCHEDULED,
                )
            )

        self.use_case = ReserveMachineUseCase(
            lab_repo=self.lab_repo,
            machine_repo=self.machine_repo,
            shift_repo=self.shift_repo,
            reservation_repo=self.reservation_repo,
            clock_port=self.clock,
            identity_directory=self.directory,
            notification_port=self.notifier,
        )

    def _save_shift(
        self,
        shift_id: str,
        day: date,
        start: time,
        end: time,
        status: ShiftStatus = ShiftStatus.SCHEDULED,
    ) -> None:
        self.shift_repo.save(Shift(shift_id, "LAB-1", "AST-1", TimeSlot(day, start, end), status))

    def test_cu09_pos1_creates_active_reservation_inside_covering_shift(self) -> None:
        result = self.use_case.execute(
            ReserveMachineCommand(
                reservation_id="RES-01",
                lab_id="LAB-1",
                machine_id="M-1",
                student_id="STU-1",
                day_date=self.monday,
                start_time=time(9, 0),
                end_time=time(11, 0),
            )
        )

        reservation = result.reservation
        self.assertEqual(reservation.reservation_id, "RES-01")
        self.assertEqual(reservation.status, ReservationStatus.ACTIVE)
        self.assertEqual(reservation.created_at, datetime(2026, 10, 5, 7, 30))
        self.assertIsNotNone(self.reservation_repo.get_by_id("RES-01"))
        self.assertEqual(len(self.notifier.for_recipient("STU-1")), 1)
        notice = self.notifier.for_recipient("STU-1")[0]
        self.assertEqual(notice.subject, "Reserva confirmada")
        self.assertIn("Su reserva RES-01 quedó confirmada", notice.body)

    def test_cu09_pos1b_accepts_slot_covered_by_contiguous_shifts(self) -> None:
        # Back-to-back shifts keep the lab open from 08:00 to 14:00
        saturday = date(2026, 10, 10)
        self._save_shift("SH-SAT-A", saturday, time(8, 0), time(12, 0))
        self._save_shift("SH-SAT-B", saturday, time(12, 0), time(14, 0))

        result = self.use_case.execute(
            ReserveMachineCommand("RES-SPAN", "LAB-1", "M-1", "STU-1", saturday, time(11, 0), time(13, 0))
        )

        self.assertEqual(result.reservation.status, ReservationStatus.ACTIVE)
        self.assertIsNotNone(self.reservation_repo.get_by_id("RES-SPAN"))

    def test_cu09_pos2_occupies_machine_and_accumulates_weekly_hours_up_to_6h(self) -> None:
        # Two completed 2h reservations earlier in the same week (4h accumulated)
        res_mon = self.use_case.execute(
            ReserveMachineCommand("RES-MON", "LAB-1", "M-1", "STU-1", self.monday, time(8, 0), time(10, 0))
        ).reservation
        res_mon.check_in(datetime(2026, 10, 5, 8, 5))
        res_mon.complete()
        self.reservation_repo.save(res_mon)

        res_tue = self.use_case.execute(
            ReserveMachineCommand("RES-TUE", "LAB-1", "M-1", "STU-1", self.tuesday, time(8, 0), time(10, 0))
        ).reservation
        res_tue.check_in(datetime(2026, 10, 6, 8, 5))
        res_tue.complete()
        self.reservation_repo.save(res_tue)

        # Third reservation of 2h brings weekly total to exactly 6h and occupies M-1
        res_wed = self.use_case.execute(
            ReserveMachineCommand("RES-WED", "LAB-1", "M-1", "STU-1", self.wednesday, time(10, 0), time(12, 0))
        ).reservation

        self.assertTrue(res_wed.is_occupying())
        weekly_total = sum(
            (
                r.duration_hours()
                for r in self.reservation_repo.list_by_student("STU-1")
                if r.counts_toward_weekly_limit()
            ),
            Decimal("0"),
        )
        self.assertEqual(weekly_total, Decimal("6"))

    def test_cu09_pos3_releases_noshow_reservation_after_15_minutes(self) -> None:
        self.use_case.execute(
            ReserveMachineCommand("RES-NS", "LAB-1", "M-1", "STU-1", self.monday, time(8, 0), time(10, 0))
        )

        # At exactly 08:15 (15 minutes elapsed), not yet overdue (rule: > 15 min)
        release_uc = ReleaseNoShowReservationsUseCase(
            reservation_repo=self.reservation_repo,
            clock_port=self.clock,
            notification_port=self.notifier,
        )
        self.clock.set_time(datetime(2026, 10, 5, 8, 15))
        early_res = release_uc.execute()
        self.assertEqual(early_res.released_count, 0)

        # At 08:16 (> 15 minutes), reservation is released and frees machine/weekly cap
        self.clock.advance(timedelta(minutes=1))
        rel_res = release_uc.execute()
        self.assertEqual(rel_res.released_count, 1)
        self.assertEqual(rel_res.released_reservation_ids, ("RES-NS",))

        updated = self.reservation_repo.get_by_id("RES-NS")
        self.assertIsNotNone(updated)
        self.assertEqual(updated.status, ReservationStatus.RELEASED_NO_SHOW)
        self.assertFalse(updated.is_occupying())
        self.assertFalse(updated.counts_toward_weekly_limit())

        # Another student can now reserve M-1 for the remaining slot 08:30-10:00
        self.use_case.execute(
            ReserveMachineCommand("RES-REBOOK", "LAB-1", "M-1", "STU-2", self.monday, time(8, 30), time(10, 0))
        )
        self.assertIsNotNone(self.reservation_repo.get_by_id("RES-REBOOK"))

    def test_cu09_ext1_rejects_out_of_service_or_wrong_lab_machine(self) -> None:
        with self.assertRaises(MachineUnavailableError):
            self.use_case.execute(
                ReserveMachineCommand("RES-OOS", "LAB-1", "M-OOS", "STU-1", self.monday, time(9, 0), time(10, 0))
            )

        with self.assertRaises(InvariantViolationError):
            self.use_case.execute(
                ReserveMachineCommand("RES-WRONG", "LAB-1", "M-OTHER", "STU-1", self.monday, time(9, 0), time(10, 0))
            )

        self.assertIsNone(self.reservation_repo.get_by_id("RES-OOS"))
        self.assertIsNone(self.reservation_repo.get_by_id("RES-WRONG"))

    def test_cu09_ext2_rejects_reservation_when_lab_is_closed_or_shift_partial(self) -> None:
        # Closed day (Friday has no shift)
        friday = date(2026, 10, 9)
        with self.assertRaises(LabClosedError):
            self.use_case.execute(
                ReserveMachineCommand("RES-CLOSED", "LAB-1", "M-1", "STU-1", friday, time(9, 0), time(11, 0))
            )

        # Partial shift coverage: shift ends at 16:00, reservation requests 15:00-17:00
        with self.assertRaises(LabClosedError):
            self.use_case.execute(
                ReserveMachineCommand("RES-PARTIAL", "LAB-1", "M-1", "STU-1", self.monday, time(15, 0), time(17, 0))
            )

        # Two shifts with a gap (12:00-12:30 uncovered)
        sunday = date(2026, 10, 11)
        self._save_shift("SH-SUN-A", sunday, time(8, 0), time(12, 0))
        self._save_shift("SH-SUN-B", sunday, time(12, 30), time(14, 0))
        with self.assertRaises(LabClosedError):
            self.use_case.execute(
                ReserveMachineCommand("RES-GAP", "LAB-1", "M-1", "STU-1", sunday, time(11, 0), time(13, 0))
            )

        # Contiguous shifts where the second one fell through (UNCOVERED)
        next_monday = date(2026, 10, 12)
        self._save_shift("SH-NM-A", next_monday, time(8, 0), time(12, 0))
        self._save_shift("SH-NM-B", next_monday, time(12, 0), time(14, 0), ShiftStatus.UNCOVERED)
        with self.assertRaises(LabClosedError):
            self.use_case.execute(
                ReserveMachineCommand("RES-UNCOV", "LAB-1", "M-1", "STU-1", next_monday, time(11, 0), time(13, 0))
            )

    def test_cu09_ext3_rejects_reservation_longer_than_2_hours(self) -> None:
        with self.assertRaises(InvariantViolationError):
            self.use_case.execute(
                ReserveMachineCommand("RES-LONG", "LAB-1", "M-1", "STU-1", self.monday, time(8, 0), time(10, 30))
            )
        self.assertIsNone(self.reservation_repo.get_by_id("RES-LONG"))

    def test_cu09_ext4_rejects_second_simultaneous_active_reservation_for_student(self) -> None:
        self.use_case.execute(
            ReserveMachineCommand("RES-A1", "LAB-1", "M-1", "STU-1", self.monday, time(9, 0), time(11, 0))
        )

        # Even on another machine/day, student still has an ACTIVE occupying reservation
        with self.assertRaises(ReservationLimitError):
            self.use_case.execute(
                ReserveMachineCommand("RES-A2", "LAB-1", "M-2", "STU-1", self.tuesday, time(9, 0), time(11, 0))
            )
        self.assertIsNone(self.reservation_repo.get_by_id("RES-A2"))

    def test_cu09_ext5_rejects_exceeding_6_weekly_reserved_hours(self) -> None:
        # Accumulate 5 hours of completed reservations in the same ISO week
        r1 = self.use_case.execute(
            ReserveMachineCommand("RES-1", "LAB-1", "M-1", "STU-1", self.monday, time(8, 0), time(10, 0))
        ).reservation
        r1.check_in(datetime(2026, 10, 5, 8, 5))
        r1.complete()
        self.reservation_repo.save(r1)

        r2 = self.use_case.execute(
            ReserveMachineCommand("RES-2", "LAB-1", "M-1", "STU-1", self.tuesday, time(8, 0), time(10, 0))
        ).reservation
        r2.check_in(datetime(2026, 10, 6, 8, 5))
        r2.complete()
        self.reservation_repo.save(r2)

        r3 = self.use_case.execute(
            ReserveMachineCommand("RES-3", "LAB-1", "M-1", "STU-1", self.wednesday, time(8, 0), time(9, 0))
        ).reservation
        r3.check_in(datetime(2026, 10, 7, 8, 5))
        r3.complete()
        self.reservation_repo.save(r3)

        # Attempting another 2h (5 + 2 = 7h > 6h weekly cap) must fail
        with self.assertRaises(ReservationLimitError):
            self.use_case.execute(
                ReserveMachineCommand("RES-4", "LAB-1", "M-1", "STU-1", self.thursday, time(8, 0), time(10, 0))
            )
        self.assertIsNone(self.reservation_repo.get_by_id("RES-4"))

    def test_cu09_ext6_rejects_overlapping_reservation_on_same_machine(self) -> None:
        self.use_case.execute(
            ReserveMachineCommand("RES-S1", "LAB-1", "M-1", "STU-1", self.monday, time(10, 0), time(12, 0))
        )

        with self.assertRaises(OverlapError):
            self.use_case.execute(
                ReserveMachineCommand("RES-S2", "LAB-1", "M-1", "STU-2", self.monday, time(11, 0), time(13, 0))
            )
        self.assertIsNone(self.reservation_repo.get_by_id("RES-S2"))

    def test_cu09_ext7_rejects_reservation_in_the_past(self) -> None:
        self.clock.set_time(datetime(2026, 10, 5, 10, 0))
        with self.assertRaises(InvariantViolationError):
            self.use_case.execute(
                ReserveMachineCommand("RES-PAST", "LAB-1", "M-1", "STU-1", self.monday, time(9, 0), time(10, 0))
            )
        self.assertIsNone(self.reservation_repo.get_by_id("RES-PAST"))
