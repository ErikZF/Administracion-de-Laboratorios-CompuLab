"""Unit tests for MarkUncoveredShiftsUseCase (statement 3.5 and 4.1).

"Si un turno termina sin que nadie haya marcado entrada, queda como no cubierto y
el coordinador de laboratorio tiene que enterarse." Students whose pending
reservation is left without an assistant are told as well.
"""

from datetime import date, datetime, time
from decimal import Decimal
import unittest

from compulab.application.use_cases import (
    MarkUncoveredShiftsUseCase,
    ReleaseNoShowReservationsUseCase,
)
from compulab.domain.entities import (
    Assistant,
    AttendanceRecord,
    Coordinator,
    Laboratory,
    MonthlyClosure,
    Reservation,
    Shift,
)
from compulab.domain.exceptions import InvariantViolationError
from compulab.domain.value_objects import (
    AssistantCategory,
    CoordinatorRole,
    Money,
    ReservationStatus,
    ShiftStatus,
    TariffPolicy,
    TimeSlot,
)
from compulab.infrastructure.fake_clock import FakeClock
from compulab.infrastructure.in_memory_repos import (
    InMemoryAssistantRepository,
    InMemoryAttendanceRepository,
    InMemoryCoordinatorRepository,
    InMemoryLaboratoryRepository,
    InMemoryMonthlyClosureRepository,
    InMemoryReservationRepository,
    InMemoryShiftRepository,
)
from compulab.infrastructure.notifications import SpyNotificationAdapter

DAY = date(2026, 11, 2)  # Monday


class MarkUncoveredShiftsUseCaseTests(unittest.TestCase):
    def setUp(self) -> None:
        self.shift_repo = InMemoryShiftRepository()
        self.attendance_repo = InMemoryAttendanceRepository()
        self.coord_repo = InMemoryCoordinatorRepository()
        self.reservation_repo = InMemoryReservationRepository()
        self.lab_repo = InMemoryLaboratoryRepository()
        self.assistant_repo = InMemoryAssistantRepository()
        self.closure_repo = InMemoryMonthlyClosureRepository()
        self.notifier = SpyNotificationAdapter()
        self.clock = FakeClock(datetime(2026, 11, 2, 10, 0))

        self.lab_repo.save(Laboratory("LAB-1", "Laboratorio 1", "Cartago", 20))
        self.lab_repo.save(Laboratory("LAB-2", "Laboratorio 2", "Cartago", 20))
        for coord in (
            Coordinator("C-SUP", "Sofía Vargas", CoordinatorRole.SUPPORT_COORDINATOR, None),
            Coordinator("C-L1", "Carlos Méndez", CoordinatorRole.LAB_COORDINATOR, "LAB-1"),
            Coordinator("C-L2", "Laura Jiménez", CoordinatorRole.LAB_COORDINATOR, "LAB-2"),
        ):
            self.coord_repo.save(coord)
        for assistant_id, name in (("AST-1", "Diego Fernández"), ("AST-2", "Mariana Castro")):
            self.assistant_repo.save(
                Assistant(assistant_id, f"2023{assistant_id[-1]}", name, AssistantCategory.CATEGORY_A, Decimal("12"))
            )

        self.use_case = MarkUncoveredShiftsUseCase(
            shift_repo=self.shift_repo,
            attendance_repo=self.attendance_repo,
            coordinator_repo=self.coord_repo,
            reservation_repo=self.reservation_repo,
            clock_port=self.clock,
            notification_port=self.notifier,
            lab_repo=self.lab_repo,
            assistant_repo=self.assistant_repo,
            closure_repo=self.closure_repo,
        )

    def _shift(
        self,
        shift_id: str,
        start: time,
        end: time,
        lab_id: str = "LAB-1",
        assistant_id: str = "AST-1",
        status: ShiftStatus = ShiftStatus.SCHEDULED,
        day: date = DAY,
    ) -> Shift:
        shift = Shift(shift_id, lab_id, assistant_id, TimeSlot(day, start, end), status)
        self.shift_repo.save(shift)
        return shift

    def _reservation(
        self,
        reservation_id: str,
        start: time,
        end: time,
        lab_id: str = "LAB-1",
        student_id: str = "STU-1",
        status: ReservationStatus = ReservationStatus.ACTIVE,
    ) -> Reservation:
        reservation = Reservation(
            reservation_id,
            lab_id,
            f"M-{lab_id}-{reservation_id}",
            student_id,
            TimeSlot(DAY, start, end),
            status,
            created_at=datetime(2026, 11, 1, 9, 0),
        )
        self.reservation_repo.save(reservation)
        return reservation

    def test_marks_ended_shift_without_checkin_uncovered_and_notifies_coordinators(self) -> None:
        self._shift("SH-1", time(8, 0), time(10, 0))

        result = self.use_case.execute()

        self.assertEqual(result.uncovered_shift_ids, ("SH-1",))
        self.assertEqual(self.shift_repo.get_by_id("SH-1").status, ShiftStatus.UNCOVERED)
        # The lab's coordinator and the support coordinator; not the other lab's.
        self.assertEqual(sorted(n.recipient_id for n in self.notifier.sent), ["C-L1", "C-SUP"])
        notice = self.notifier.for_recipient("C-L1")[0]
        self.assertEqual(notice.subject, "Turno no cubierto: Laboratorio 1")
        self.assertIn("SH-1", notice.body)
        self.assertIn("Diego Fernández (AST-1)", notice.body)
        self.assertIn("2026-11-02, de 08:00 a 10:00", notice.body)
        self.assertEqual(self.notifier.for_recipient("C-L2"), [])

    def test_shift_still_running_or_with_attendance_is_not_marked(self) -> None:
        self._shift("SH-RUNNING", time(9, 0), time(11, 0), lab_id="LAB-2", assistant_id="AST-2")
        self._shift("SH-ATTENDED", time(7, 0), time(9, 0))
        self._shift("SH-LATE", time(9, 0), time(9, 30))
        # Closed attendance on one shift, an open (late) check-in on the other.
        self.attendance_repo.save(
            AttendanceRecord("AR-1", "SH-ATTENDED", "AST-1", "LAB-1", datetime(2026, 11, 2, 7, 0), datetime(2026, 11, 2, 9, 0))
        )
        self.attendance_repo.save(
            AttendanceRecord("AR-2", "SH-LATE", "AST-1", "LAB-1", datetime(2026, 11, 2, 9, 20))
        )

        result = self.use_case.execute()

        self.assertEqual(result.uncovered_shift_ids, ())
        for shift_id in ("SH-RUNNING", "SH-ATTENDED", "SH-LATE"):
            self.assertEqual(self.shift_repo.get_by_id(shift_id).status, ShiftStatus.SCHEDULED)
        self.assertEqual(self.notifier.sent, [])

    def test_shift_ending_exactly_now_is_uncovered(self) -> None:
        self._shift("SH-1", time(8, 0), time(10, 0))
        self.clock.set_time(datetime(2026, 11, 2, 9, 59))
        self.assertEqual(self.use_case.execute().uncovered_shift_ids, ())
        self.clock.set_time(datetime(2026, 11, 2, 10, 0))
        self.assertEqual(self.use_case.execute().uncovered_shift_ids, ("SH-1",))

    def test_completed_and_already_uncovered_shifts_are_left_alone_and_rerun_is_idempotent(self) -> None:
        self._shift("SH-DONE", time(6, 0), time(7, 0), status=ShiftStatus.COMPLETED)
        self._shift("SH-1", time(8, 0), time(10, 0))

        self.assertEqual(self.use_case.execute().uncovered_shift_ids, ("SH-1",))
        sent_after_first_run = len(self.notifier.sent)
        self.assertEqual(self.use_case.execute().uncovered_shift_ids, ())
        self.assertEqual(len(self.notifier.sent), sent_after_first_run)
        self.assertEqual(self.shift_repo.get_by_id("SH-DONE").status, ShiftStatus.COMPLETED)
        # The domain state machine: only SCHEDULED -> UNCOVERED.
        with self.assertRaises(InvariantViolationError):
            self.shift_repo.get_by_id("SH-DONE").mark_uncovered()

    def test_cancels_and_notifies_only_reservations_left_without_coverage(self) -> None:
        self._shift("SH-1", time(8, 0), time(10, 0))  # ends with no check-in
        self._shift("SH-2", time(10, 0), time(12, 0), assistant_id="AST-2")  # next shift, still SCHEDULED
        # Starts 10 minutes before SH-1 ends: still inside its 15-minute grace window.
        crossing = self._reservation("R-CROSS", time(9, 50), time(11, 50), student_id="STU-1")
        # Entirely inside SH-2: still covered.
        later = self._reservation("R-LATER", time(10, 30), time(11, 30), student_id="STU-2")
        # Student already in the lab: not touched.
        inside = self._reservation(
            "R-IN", time(9, 0), time(11, 0), student_id="STU-3", status=ReservationStatus.CHECKED_IN
        )
        # Another lab: not touched.
        other_lab = self._reservation("R-OTHER", time(9, 50), time(11, 0), lab_id="LAB-2", student_id="STU-4")

        result = self.use_case.execute()

        self.assertEqual(result.uncovered_shift_ids, ("SH-1",))
        self.assertEqual(result.cancelled_reservation_ids, ("R-CROSS",))
        self.assertEqual(crossing.status, ReservationStatus.CANCELLED_BY_SYSTEM)
        self.assertEqual(self.reservation_repo.get_by_id("R-CROSS").status, ReservationStatus.CANCELLED_BY_SYSTEM)
        self.assertEqual(later.status, ReservationStatus.ACTIVE)
        self.assertEqual(inside.status, ReservationStatus.CHECKED_IN)
        self.assertEqual(other_lab.status, ReservationStatus.ACTIVE)

        student_notices = self.notifier.for_recipient("STU-1")
        self.assertEqual(len(student_notices), 1)
        self.assertEqual(student_notices[0].subject, "Reserva cancelada: turno sin asistente")
        self.assertIn("R-CROSS", student_notices[0].body)
        self.assertIn("Laboratorio 1", student_notices[0].body)
        for student_id in ("STU-2", "STU-3", "STU-4"):
            self.assertEqual(self.notifier.for_recipient(student_id), [])

    def test_keeps_reservations_still_covered_by_a_completed_shift(self) -> None:
        self._shift("SH-1", time(8, 0), time(10, 0))
        self._shift("SH-DONE", time(8, 0), time(10, 0), assistant_id="AST-2", status=ShiftStatus.COMPLETED)
        reservation = self._reservation("R-1", time(9, 50), time(10, 0))

        result = self.use_case.execute()

        self.assertEqual(result.uncovered_shift_ids, ("SH-1",))
        self.assertEqual(result.cancelled_reservation_ids, ())
        self.assertEqual(reservation.status, ReservationStatus.ACTIVE)

    def test_shifts_of_a_closed_month_are_not_corrected(self) -> None:
        self.clock.set_time(datetime(2026, 11, 2, 10, 0))
        self._shift("SH-OCT", time(8, 0), time(10, 0), day=date(2026, 10, 30))
        self._shift("SH-NOV", time(8, 0), time(10, 0))
        policy = TariffPolicy("TP-1", date(2026, 1, 1), Money("2000"), Money("2500"), Decimal("25"))
        self.closure_repo.save(
            MonthlyClosure(2026, 10, datetime(2026, 11, 1, 8, 0), "C-SUP", policy, (), Money("0"), Decimal("0"), "ref")
        )

        result = self.use_case.execute()

        self.assertEqual(result.uncovered_shift_ids, ("SH-NOV",))
        self.assertEqual(self.shift_repo.get_by_id("SH-OCT").status, ShiftStatus.SCHEDULED)

    def test_works_without_notification_port_and_optional_repositories(self) -> None:
        self._shift("SH-1", time(8, 0), time(10, 0))
        self._reservation("R-1", time(9, 50), time(10, 30))
        minimal = MarkUncoveredShiftsUseCase(
            shift_repo=self.shift_repo,
            attendance_repo=self.attendance_repo,
            coordinator_repo=self.coord_repo,
            reservation_repo=self.reservation_repo,
            clock_port=self.clock,
        )

        result = minimal.execute()

        self.assertEqual(result.uncovered_shift_ids, ("SH-1",))
        self.assertEqual(result.cancelled_reservation_ids, ("R-1",))
        self.assertEqual(self.notifier.sent, [])

    def test_noshow_release_does_not_blame_student_when_shift_has_no_checkin(self) -> None:
        self._shift("SH-NOCHECKIN", time(8, 0), time(12, 0))
        res = self._reservation("R-BLAMELESS", time(8, 0), time(10, 0), student_id="STU-1")
        self.clock.set_time(datetime(2026, 11, 2, 8, 16))

        release_uc = ReleaseNoShowReservationsUseCase(
            reservation_repo=self.reservation_repo,
            clock_port=self.clock,
            notification_port=self.notifier,
            shift_repo=self.shift_repo,
            attendance_repo=self.attendance_repo,
            lab_repo=self.lab_repo,
            coordinator_repo=self.coord_repo,
        )
        result = release_uc.execute()

        # Student is NOT blamed for no-show; reservation is cancelled by system instead.
        self.assertEqual(result.released_count, 0)
        self.assertEqual(result.released_reservation_ids, ())
        self.assertEqual(
            self.reservation_repo.get_by_id(res.reservation_id).status,
            ReservationStatus.CANCELLED_BY_SYSTEM,
        )
        student_notices = self.notifier.for_recipient("STU-1")
        self.assertEqual(len(student_notices), 1)
        self.assertEqual(student_notices[0].subject, "Reserva cancelada: turno sin asistente")
        self.assertIn("no se registra como ausencia", student_notices[0].body)

        # Lab coordinator and support coordinator are alerted that the shift has no check-in.
        self.assertEqual(len(self.notifier.for_recipient("C-L1")), 1)
        self.assertEqual(len(self.notifier.for_recipient("C-SUP")), 1)
        self.assertIn("SH-NOCHECKIN", self.notifier.for_recipient("C-L1")[0].body)
        self.assertEqual(self.notifier.for_recipient("C-L2"), [])

    def test_noshow_release_still_releases_when_assistant_checked_in(self) -> None:
        self._shift("SH-OPENED", time(8, 0), time(12, 0))
        self.attendance_repo.save(
            AttendanceRecord("AR-1", "SH-OPENED", "AST-1", "LAB-1", datetime(2026, 11, 2, 7, 55))
        )
        res = self._reservation("R-NOSHOW", time(8, 0), time(10, 0), student_id="STU-1")
        self.clock.set_time(datetime(2026, 11, 2, 8, 16))

        release_uc = ReleaseNoShowReservationsUseCase(
            reservation_repo=self.reservation_repo,
            clock_port=self.clock,
            notification_port=self.notifier,
            shift_repo=self.shift_repo,
            attendance_repo=self.attendance_repo,
            lab_repo=self.lab_repo,
            coordinator_repo=self.coord_repo,
        )
        result = release_uc.execute()

        self.assertEqual(result.released_count, 1)
        self.assertEqual(result.released_reservation_ids, ("R-NOSHOW",))
        self.assertEqual(
            self.reservation_repo.get_by_id(res.reservation_id).status,
            ReservationStatus.RELEASED_NO_SHOW,
        )
        self.assertEqual(
            self.notifier.for_recipient("STU-1")[0].subject,
            "Reserva liberada por no presentarse",
        )


if __name__ == "__main__":
    unittest.main()
