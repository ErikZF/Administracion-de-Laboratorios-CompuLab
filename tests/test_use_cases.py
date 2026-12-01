"""Integration tests for application use cases using infrastructure doubles."""

from contextlib import contextmanager
from datetime import date, datetime, time
from decimal import Decimal
import unittest

from compulab.application.dtos import (
    AdminCloseAttendanceCommand,
    AssignShiftCommand,
    CancelReservationCommand,
    ChangeMachineStatusCommand,
    CheckInCommand,
    CheckInReservationCommand,
    CheckOutCommand,
    CloseMonthCommand,
    CompleteReservationCommand,
    ReserveMachineCommand,
)
from compulab.application.use_cases import (
    AssignShiftUseCase,
    ChangeMachineStatusUseCase,
    CloseMonthUseCase,
    ManageReservationUseCase,
    RecordAttendanceUseCase,
    ReleaseNoShowReservationsUseCase,
    ReserveMachineUseCase,
)
from compulab.domain.entities import (
    Assistant,
    AttendanceRecord,
    Coordinator,
    Laboratory,
    Machine,
    MonthlyClosure,
    Reservation,
    Shift,
)
from compulab.domain.exceptions import (
    AttendanceAlreadyOpenError,
    AttendanceTooShortError,
    AuthorizationError,
    InactiveAssistantError,
    InvariantViolationError,
    MonthClosureError,
    NotFoundError,
    StateConflictError,
)
from compulab.domain.ports import StudentProfile
from compulab.domain.value_objects import (
    AssistantCategory,
    AvailabilityBlock,
    CoordinatorRole,
    MachineStatus,
    Money,
    ReservationStatus,
    ShiftStatus,
    TariffPolicy,
    TimeSlot,
)
from compulab.infrastructure.directory import FakeIdentityDirectory
from compulab.infrastructure.exporters import CsvBecasFileExporter
from compulab.infrastructure.fake_clock import FakeClock
from compulab.infrastructure.in_memory_repos import (
    InMemoryAssistantRepository,
    InMemoryAttendanceRepository,
    InMemoryCoordinatorRepository,
    InMemoryLaboratoryRepository,
    InMemoryMachineRepository,
    InMemoryMonthlyClosureRepository,
    InMemoryReservationRepository,
    InMemoryShiftRepository,
    InMemoryTariffPolicyRepository,
)
from compulab.infrastructure.notifications import SpyNotificationAdapter


class UseCasesTests(unittest.TestCase):
    def test_end_to_end_shift_reservation_noshow_and_month_closure(self) -> None:
        coord_repo = InMemoryCoordinatorRepository()
        lab_repo = InMemoryLaboratoryRepository()
        assistant_repo = InMemoryAssistantRepository()
        shift_repo = InMemoryShiftRepository()
        machine_repo = InMemoryMachineRepository()
        reservation_repo = InMemoryReservationRepository()
        attendance_repo = InMemoryAttendanceRepository()
        policy_repo = InMemoryTariffPolicyRepository()
        closure_repo = InMemoryMonthlyClosureRepository()
        notifier = SpyNotificationAdapter()
        exporter = CsvBecasFileExporter()
        directory = FakeIdentityDirectory([StudentProfile("STU-100", "Maria Perez", "mperez@uni.ac.cr", active=True)])
        clock = FakeClock(datetime(2026, 10, 5, 7, 30))

        lab_coord = Coordinator("C-LAB1", "Jorge", CoordinatorRole.LAB_COORDINATOR, "LAB-1")
        support_coord = Coordinator("C-SUP", "Sofia", CoordinatorRole.SUPPORT_COORDINATOR, None)
        coord_repo.save(lab_coord)
        coord_repo.save(support_coord)

        lab_repo.save(Laboratory("LAB-1", "Lab Alpha", "Cartago", 15))
        machine_repo.save(Machine("M-1", "LAB-1", "PC-01"))
        assistant_repo.save(
            Assistant(
                "A-1",
                "STU-A1",
                "Elena Mora",
                AssistantCategory.CATEGORY_B,
                Decimal("10"),
                availability=(AvailabilityBlock("LAB-1", 0, time(8, 0), time(14, 0)),),
            )
        )
        policy_repo.save(
            TariffPolicy(
                "TP-2026",
                date(2026, 1, 1),
                Money("2000", "CRC"),
                Money("2500", "CRC"),
                Decimal("20"),
            )
        )

        # 1. Assign shift (CU-04)
        assign_uc = AssignShiftUseCase(
            coord_repo, lab_repo, assistant_repo, shift_repo, clock, notification_port=notifier
        )
        shift_res = assign_uc.execute(
            AssignShiftCommand(
                shift_id="SH-1",
                coordinator_id="C-LAB1",
                lab_id="LAB-1",
                assistant_id="A-1",
                day_date=date(2026, 10, 5),
                start_time=time(8, 0),
                end_time=time(12, 0),
            )
        )
        self.assertEqual(shift_res.shift.shift_id, "SH-1")

        # 2. Reserve machine (CU-09)
        reserve_uc = ReserveMachineUseCase(
            lab_repo,
            machine_repo,
            shift_repo,
            reservation_repo,
            clock,
            identity_directory=directory,
            notification_port=notifier,
        )
        res_out = reserve_uc.execute(
            ReserveMachineCommand(
                reservation_id="RES-1",
                lab_id="LAB-1",
                machine_id="M-1",
                student_id="STU-100",
                day_date=date(2026, 10, 5),
                start_time=time(8, 0),
                end_time=time(10, 0),
            )
        )
        self.assertEqual(res_out.reservation.status, ReservationStatus.ACTIVE)

        # 3. Release no-show after 16 minutes
        clock.set_time(datetime(2026, 10, 5, 8, 16))
        release_uc = ReleaseNoShowReservationsUseCase(reservation_repo, clock, notification_port=notifier)
        rel_out = release_uc.execute()
        self.assertEqual(rel_out.released_count, 1)
        self.assertEqual(rel_out.released_reservation_ids, ("RES-1",))
        released_notice = notifier.for_recipient(res_out.reservation.student_id)[-1]
        self.assertEqual(released_notice.subject, "Reserva liberada por no presentarse")
        self.assertIn("Se liberó su reserva RES-1", released_notice.body)

        # 4. Attendance with unpaid excess hours (12h > 10h cap)
        attendance_repo.save(
            AttendanceRecord(
                "AR-1",
                "SH-1",
                "A-1",
                "LAB-1",
                datetime(2026, 10, 5, 8, 0),
                datetime(2026, 10, 5, 20, 0),
            )
        )

        # 5. Close Month (CU-12)
        close_uc = CloseMonthUseCase(
            coord_repo,
            assistant_repo,
            attendance_repo,
            policy_repo,
            closure_repo,
            exporter,
            notifier,
            clock,
            shift_repo=shift_repo,
        )

        # Cannot close before Nov 1
        with self.assertRaises(MonthClosureError):
            close_uc.execute(CloseMonthCommand(2026, 10, "C-SUP"))

        clock.set_time(datetime(2026, 11, 1, 9, 0))

        # Lab coordinator cannot close month
        with self.assertRaises(AuthorizationError):
            close_uc.execute(CloseMonthCommand(2026, 10, "C-LAB1"))

        notifier.clear()
        close_res = close_uc.execute(CloseMonthCommand(2026, 10, "C-SUP"))
        self.assertEqual(close_res.closure.total_payout, Money("25000.00", "CRC"))
        self.assertEqual(close_res.closure.total_excess_hours, Decimal("2"))
        self.assertIn("becas_payroll_2026_10.csv", close_res.export_artifact.filename)
        self.assertIn("Elena Mora", close_res.export_artifact.content)

        # Support coordinator received excess alert + summary notification
        sup_msgs = notifier.for_recipient("C-SUP")
        self.assertEqual(len(sup_msgs), 2)
        self.assertTrue(any("Horas sobre el tope sin pagar" in msg.subject for msg in sup_msgs))
        self.assertTrue(any(msg.subject == "Mes cerrado (2026-10)" for msg in sup_msgs))

        # Cannot close the same month twice
        with self.assertRaises(MonthClosureError):
            close_uc.execute(CloseMonthCommand(2026, 10, "C-SUP"))


def _assistant(assistant_id: str) -> Assistant:
    return Assistant(
        assistant_id,
        f"STU-{assistant_id}",
        f"Assistant {assistant_id}",
        AssistantCategory.CATEGORY_A,
        Decimal("12"),
        availability=(AvailabilityBlock("LAB-1", 0, time(8, 0), time(18, 0)),),
    )


class ChangeMachineStatusUseCaseTests(unittest.TestCase):
    """Statement 4.2: who may take a machine out of service / repair it, and what it cancels."""

    MONDAY = date(2026, 10, 5)

    def setUp(self) -> None:
        self.machine_repo = InMemoryMachineRepository()
        self.reservation_repo = InMemoryReservationRepository()
        self.shift_repo = InMemoryShiftRepository()
        self.attendance_repo = InMemoryAttendanceRepository()
        self.assistant_repo = InMemoryAssistantRepository()
        self.coordinator_repo = InMemoryCoordinatorRepository()
        self.lab_repo = InMemoryLaboratoryRepository()
        self.notifier = SpyNotificationAdapter()
        self.clock = FakeClock(datetime(2026, 10, 5, 9, 0))

        self.lab_repo.save(Laboratory("LAB-1", "Lab Alpha", "Cartago", 10))
        self.lab_repo.save(Laboratory("LAB-2", "Lab Beta", "Cartago", 10))
        self.machine_repo.save(Machine("M-1", "LAB-1", "PC-01"))
        self.machine_repo.save(Machine("M-2", "LAB-1", "PC-02"))
        for assistant_id in ("A-DUTY", "A-OTHER", "A-OPEN"):
            self.assistant_repo.save(_assistant(assistant_id))
        self.coordinator_repo.save(Coordinator("C-LAB1", "Jorge", CoordinatorRole.LAB_COORDINATOR, "LAB-1"))
        self.coordinator_repo.save(Coordinator("C-LAB2", "Ana", CoordinatorRole.LAB_COORDINATOR, "LAB-2"))
        self.coordinator_repo.save(Coordinator("C-SUP", "Sofia", CoordinatorRole.SUPPORT_COORDINATOR, None))

        # A-DUTY covers LAB-1 08:00-12:00; A-OTHER only LAB-2; A-OPEN has a later LAB-1
        # shift but is clocked in in LAB-1 already.
        self.shift_repo.save(Shift("SH-1", "LAB-1", "A-DUTY", TimeSlot(self.MONDAY, time(8, 0), time(12, 0))))
        self.shift_repo.save(Shift("SH-2", "LAB-2", "A-OTHER", TimeSlot(self.MONDAY, time(8, 0), time(12, 0))))
        self.shift_repo.save(Shift("SH-3", "LAB-1", "A-OPEN", TimeSlot(self.MONDAY, time(14, 0), time(16, 0))))
        self.attendance_repo.save(AttendanceRecord("AR-1", "SH-3", "A-OPEN", "LAB-1", datetime(2026, 10, 5, 8, 50)))

        self.use_case = ChangeMachineStatusUseCase(
            machine_repo=self.machine_repo,
            reservation_repo=self.reservation_repo,
            shift_repo=self.shift_repo,
            attendance_repo=self.attendance_repo,
            assistant_repo=self.assistant_repo,
            coordinator_repo=self.coordinator_repo,
            clock_port=self.clock,
            notification_port=self.notifier,
            lab_repo=self.lab_repo,
        )

    def _reservation(self, res_id: str, machine_id: str, student: str, start: time, end: time) -> Reservation:
        reservation = Reservation(
            res_id,
            "LAB-1",
            machine_id,
            student,
            TimeSlot(self.MONDAY, start, end),
            created_at=datetime(2026, 10, 4, 10, 0),
        )
        self.reservation_repo.save(reservation)
        return reservation

    def _cmd(self, actor_id: str, machine_id: str = "M-1") -> ChangeMachineStatusCommand:
        return ChangeMachineStatusCommand(machine_id=machine_id, actor_id=actor_id)

    def test_on_duty_assistant_marks_out_of_service_cancelling_future_pending_reservations(self) -> None:
        pending = self._reservation("RES-PENDING", "M-1", "STU-1", time(10, 0), time(12, 0))
        in_use = self._reservation("RES-IN-USE", "M-1", "STU-2", time(8, 30), time(10, 0))
        in_use.check_in(datetime(2026, 10, 5, 8, 35))
        self.reservation_repo.save(in_use)
        over = self._reservation("RES-OVER", "M-1", "STU-3", time(7, 0), time(8, 0))
        other_machine = self._reservation("RES-M2", "M-2", "STU-4", time(10, 0), time(11, 0))

        result = self.use_case.execute(self._cmd("A-DUTY"))

        self.assertEqual(result.machine.status, MachineStatus.OUT_OF_SERVICE)
        self.assertEqual(self.machine_repo.get_by_id("M-1").status, MachineStatus.OUT_OF_SERVICE)
        self.assertEqual(result.cancelled_reservation_ids, ("RES-PENDING",))
        self.assertEqual(
            self.reservation_repo.get_by_id(pending.reservation_id).status, ReservationStatus.CANCELLED_BY_SYSTEM
        )
        self.assertEqual(self.reservation_repo.get_by_id(in_use.reservation_id).status, ReservationStatus.CHECKED_IN)
        self.assertEqual(self.reservation_repo.get_by_id(over.reservation_id).status, ReservationStatus.ACTIVE)
        self.assertEqual(self.reservation_repo.get_by_id(other_machine.reservation_id).status, ReservationStatus.ACTIVE)
        self.assertEqual([n.recipient_id for n in self.notifier.sent], ["STU-1"])
        notice = self.notifier.sent[0]
        self.assertEqual(notice.subject, "Reserva cancelada: equipo fuera de servicio")
        self.assertIn("RES-PENDING", notice.body)
        self.assertIn("PC-01 de Lab Alpha del 2026-10-05, de 10:00 a 12:00", notice.body)

    def test_assistant_with_open_attendance_in_the_lab_is_on_duty(self) -> None:
        result = self.use_case.mark_out_of_service(self._cmd("A-OPEN"))
        self.assertEqual(result.machine.status, MachineStatus.OUT_OF_SERVICE)

    def test_shift_counts_from_fifteen_minutes_before_its_start(self) -> None:
        self.clock.set_time(datetime(2026, 10, 5, 7, 44))
        with self.assertRaises(AuthorizationError):
            self.use_case.execute(self._cmd("A-DUTY"))
        self.clock.set_time(datetime(2026, 10, 5, 7, 45))
        self.assertEqual(self.use_case.execute(self._cmd("A-DUTY")).machine.status, MachineStatus.OUT_OF_SERVICE)

    def test_assistant_not_on_duty_in_that_lab_or_coordinator_cannot_mark_out_of_service(self) -> None:
        self._reservation("RES-PENDING", "M-1", "STU-1", time(10, 0), time(12, 0))
        for actor in ("A-OTHER", "C-LAB1", "C-SUP", "NOBODY", ""):
            with self.subTest(actor=actor), self.assertRaises(AuthorizationError):
                self.use_case.execute(self._cmd(actor))
        self.assertEqual(self.machine_repo.get_by_id("M-1").status, MachineStatus.IN_SERVICE)
        self.assertEqual(self.reservation_repo.get_by_id("RES-PENDING").status, ReservationStatus.ACTIVE)
        self.assertEqual(self.notifier.sent, [])

    def test_shift_that_ended_or_is_not_scheduled_does_not_make_the_assistant_on_duty(self) -> None:
        self.clock.set_time(datetime(2026, 10, 5, 12, 0))
        with self.assertRaises(AuthorizationError):
            self.use_case.execute(self._cmd("A-DUTY"))
        self.clock.set_time(datetime(2026, 10, 5, 9, 0))
        shift = self.shift_repo.get_by_id("SH-1")
        shift.mark_uncovered()
        self.shift_repo.save(shift)
        with self.assertRaises(AuthorizationError):
            self.use_case.execute(self._cmd("A-DUTY"))

    def test_repaired_by_on_duty_assistant_or_coordinator_of_the_lab(self) -> None:
        for actor in ("A-DUTY", "C-LAB1", "C-SUP"):
            with self.subTest(actor=actor):
                self.machine_repo.save(Machine("M-1", "LAB-1", "PC-01", MachineStatus.OUT_OF_SERVICE))
                result = self.use_case.execute(self._cmd(actor))
                self.assertEqual(result.machine.status, MachineStatus.IN_SERVICE)
                self.assertEqual(result.cancelled_reservation_ids, ())
                self.assertEqual(self.machine_repo.get_by_id("M-1").status, MachineStatus.IN_SERVICE)

    def test_repair_rejected_for_assistant_off_duty_or_coordinator_of_another_lab(self) -> None:
        self.machine_repo.save(Machine("M-1", "LAB-1", "PC-01", MachineStatus.OUT_OF_SERVICE))
        for actor in ("A-OTHER", "C-LAB2", "NOBODY"):
            with self.subTest(actor=actor), self.assertRaises(AuthorizationError):
                self.use_case.mark_repaired(self._cmd(actor))
        self.assertEqual(self.machine_repo.get_by_id("M-1").status, MachineStatus.OUT_OF_SERVICE)

    def test_unknown_machine_and_explicit_transition_from_the_wrong_state(self) -> None:
        with self.assertRaises(NotFoundError):
            self.use_case.execute(self._cmd("A-DUTY", machine_id="M-NOPE"))
        with self.assertRaises(StateConflictError):
            self.use_case.mark_repaired(self._cmd("A-DUTY"))
        self.use_case.mark_out_of_service(self._cmd("A-DUTY"))
        with self.assertRaises(StateConflictError):
            self.use_case.mark_out_of_service(self._cmd("A-DUTY"))

    def test_inactive_assistant_cannot_change_machine_status(self) -> None:
        assistant = self.assistant_repo.get_by_id("A-DUTY")
        assistant.resign()
        self.assistant_repo.save(assistant)
        with self.assertRaises(InactiveAssistantError):
            self.use_case.mark_out_of_service(self._cmd("A-DUTY"))
        self.machine_repo.save(Machine("M-1", "LAB-1", "PC-01", MachineStatus.OUT_OF_SERVICE))
        with self.assertRaises(InactiveAssistantError):
            self.use_case.mark_repaired(self._cmd("A-DUTY"))


class RecordAttendanceUseCaseTests(unittest.TestCase):
    """Statement 3.5: check-in/check-out rules of the attendance use case."""

    def setUp(self) -> None:
        self.assistant_repo = InMemoryAssistantRepository()
        self.shift_repo = InMemoryShiftRepository()
        self.attendance_repo = InMemoryAttendanceRepository()
        self.clock = FakeClock(datetime(2026, 10, 5, 7, 55))
        self.assistant_repo.save(_assistant("A-1"))
        self.assistant_repo.save(_assistant("A-2"))
        day = date(2026, 10, 5)
        self.shift_repo.save(Shift("SH-1", "LAB-1", "A-1", TimeSlot(day, time(8, 0), time(12, 0))))
        self.shift_repo.save(Shift("SH-2", "LAB-1", "A-1", TimeSlot(day, time(13, 0), time(15, 0))))
        self.use_case = RecordAttendanceUseCase(
            assistant_repo=self.assistant_repo,
            shift_repo=self.shift_repo,
            attendance_repo=self.attendance_repo,
            clock_port=self.clock,
        )

    def test_check_in_then_check_out_records_real_times(self) -> None:
        opened = self.use_case.check_in(CheckInCommand("AR-1", "A-1", "SH-1")).record
        self.assertEqual(opened.check_in, datetime(2026, 10, 5, 7, 55))
        self.assertEqual(opened.lab_id, "LAB-1")
        self.assertFalse(self.attendance_repo.get_by_id("AR-1").is_closed())

        self.clock.set_time(datetime(2026, 10, 5, 11, 25))
        closed = self.use_case.check_out(CheckOutCommand("A-1")).record
        self.assertEqual(closed.record_id, "AR-1")
        self.assertEqual(self.attendance_repo.get_by_id("AR-1").check_out, datetime(2026, 10, 5, 11, 25))
        self.assertEqual(closed.worked_hours(), Decimal("3.5"))

    def test_check_in_rejects_unknown_ids_foreign_and_non_scheduled_shifts(self) -> None:
        with self.assertRaises(NotFoundError):
            self.use_case.check_in(CheckInCommand("AR-1", "A-NOPE", "SH-1"))
        with self.assertRaises(NotFoundError):
            self.use_case.check_in(CheckInCommand("AR-1", "A-1", "SH-NOPE"))
        with self.assertRaises(StateConflictError):
            self.use_case.check_in(CheckInCommand("AR-1", "A-2", "SH-1"))
        shift = self.shift_repo.get_by_id("SH-1")
        shift.mark_uncovered()
        self.shift_repo.save(shift)
        self.assertEqual(shift.status, ShiftStatus.UNCOVERED)
        with self.assertRaises(StateConflictError):
            self.use_case.check_in(CheckInCommand("AR-1", "A-1", "SH-1"))
        self.assertIsNone(self.attendance_repo.get_by_id("AR-1"))

    def test_second_check_in_while_a_record_is_open_is_rejected(self) -> None:
        self.use_case.check_in(CheckInCommand("AR-1", "A-1", "SH-1"))
        for shift_id in ("SH-1", "SH-2"):
            with self.subTest(shift_id=shift_id), self.assertRaises(AttendanceAlreadyOpenError):
                self.use_case.check_in(CheckInCommand("AR-2", "A-1", shift_id))
        self.assertIsNone(self.attendance_repo.get_by_id("AR-2"))

    def test_check_out_needs_an_open_record_and_at_least_one_minute(self) -> None:
        with self.assertRaises(NotFoundError):
            self.use_case.check_out(CheckOutCommand("A-1"))
        self.use_case.check_in(CheckInCommand("AR-1", "A-1", "SH-1"))
        with self.assertRaises(NotFoundError):
            self.use_case.check_out(CheckOutCommand("A-1", shift_id="SH-2"))
        self.clock.set_time(datetime(2026, 10, 5, 7, 55, 40))
        with self.assertRaises(AttendanceTooShortError):
            self.use_case.check_out(CheckOutCommand("A-1"))
        self.assertFalse(self.attendance_repo.get_by_id("AR-1").is_closed())
        self.clock.set_time(datetime(2026, 10, 5, 7, 56))
        self.assertTrue(self.use_case.check_out(CheckOutCommand("A-1", shift_id="SH-1")).record.is_closed())

    def test_check_in_rejects_too_early_too_late_inactive_closed_month_and_duplicate_shift(self) -> None:
        # Too early (>15 min before 08:00)
        self.clock.set_time(datetime(2026, 10, 5, 7, 44))
        with self.assertRaises(StateConflictError):
            self.use_case.check_in(CheckInCommand("AR-EARLY", "A-1", "SH-1"))

        # At or after shift end (12:00)
        self.clock.set_time(datetime(2026, 10, 5, 12, 0))
        with self.assertRaises(StateConflictError):
            self.use_case.check_in(CheckInCommand("AR-LATE", "A-1", "SH-1"))

        # Inactive assistant
        self.clock.set_time(datetime(2026, 10, 5, 7, 55))
        a1 = self.assistant_repo.get_by_id("A-1")
        a1.resign()
        self.assistant_repo.save(a1)
        with self.assertRaises(InactiveAssistantError):
            self.use_case.check_in(CheckInCommand("AR-INACT", "A-1", "SH-1"))

        # Restore active A-1 and test duplicate attendance on same shift after check-out
        self.assistant_repo.save(_assistant("A-1"))
        self.use_case.check_in(CheckInCommand("AR-1", "A-1", "SH-1"))
        self.clock.set_time(datetime(2026, 10, 5, 9, 0))
        self.use_case.check_out(CheckOutCommand("A-1"))
        with self.assertRaises(StateConflictError):
            self.use_case.check_in(CheckInCommand("AR-DUP", "A-1", "SH-1"))

        # Closed month check
        closure_repo = InMemoryMonthlyClosureRepository()
        policy = TariffPolicy("TP-1", date(2026, 1, 1), Money("2000"), Money("2500"), Decimal("25"))
        closure_repo.save(
            MonthlyClosure(2026, 10, datetime(2026, 11, 1, 8, 0), "C-SUP", policy, (), Money("0"), Decimal("0"), "ref")
        )
        uc_with_closure = RecordAttendanceUseCase(
            assistant_repo=self.assistant_repo,
            shift_repo=self.shift_repo,
            attendance_repo=self.attendance_repo,
            clock_port=self.clock,
            closure_repo=closure_repo,
        )
        self.clock.set_time(datetime(2026, 10, 5, 13, 0))
        with self.assertRaises(StateConflictError):
            uc_with_closure.check_in(CheckInCommand("AR-CLOSED", "A-1", "SH-2"))

    def test_admin_close_open_record_by_authorized_coordinator(self) -> None:
        coord_repo = InMemoryCoordinatorRepository()
        coord_repo.save(Coordinator("C-LAB1", "Jorge", CoordinatorRole.LAB_COORDINATOR, "LAB-1"))
        coord_repo.save(Coordinator("C-LAB2", "Ana", CoordinatorRole.LAB_COORDINATOR, "LAB-2"))
        notifier = SpyNotificationAdapter()
        uc = RecordAttendanceUseCase(
            assistant_repo=self.assistant_repo,
            shift_repo=self.shift_repo,
            attendance_repo=self.attendance_repo,
            clock_port=self.clock,
            coordinator_repo=coord_repo,
            notification_port=notifier,
        )
        uc.check_in(CheckInCommand("AR-OPEN", "A-1", "SH-1"))

        # Coordinator of another lab is rejected
        with self.assertRaises(AuthorizationError):
            uc.admin_close_open_record(
                AdminCloseAttendanceCommand("AR-OPEN", "C-LAB2", datetime(2026, 10, 5, 11, 30), "Olvidó marcar salida")
            )
        # Empty reason is rejected
        with self.assertRaises(InvariantViolationError):
            uc.admin_close_open_record(
                AdminCloseAttendanceCommand("AR-OPEN", "C-LAB1", datetime(2026, 10, 5, 11, 30), "   ")
            )
        # Check-out after shift end is rejected
        with self.assertRaises(InvariantViolationError):
            uc.admin_close_open_record(
                AdminCloseAttendanceCommand("AR-OPEN", "C-LAB1", datetime(2026, 10, 5, 12, 30), "Olvidó marcar salida")
            )

        closed = uc.admin_close_open_record(
            AdminCloseAttendanceCommand("AR-OPEN", "C-LAB1", datetime(2026, 10, 5, 12, 0), "Olvidó marcar salida")
        ).record
        self.assertTrue(closed.is_closed())
        self.assertEqual(closed.check_out, datetime(2026, 10, 5, 12, 0))
        self.assertEqual(sorted(n.recipient_id for n in notifier.sent), ["A-1", "C-LAB1"])
        self.assertIn("Olvidó marcar salida", notifier.for_recipient("A-1")[0].body)


class _SpyUnitOfWork:
    def __init__(self) -> None:
        self.committed = 0
        self.rolled_back = 0

    @contextmanager
    def transaction(self):
        try:
            yield
        except Exception:
            self.rolled_back += 1
            raise
        self.committed += 1


class ManageReservationUseCaseTests(unittest.TestCase):
    """C3 & M3: reservation lifecycle authorization, check-in window, and UoW."""

    MONDAY = date(2026, 10, 5)

    def setUp(self) -> None:
        self.reservation_repo = InMemoryReservationRepository()
        self.shift_repo = InMemoryShiftRepository()
        self.attendance_repo = InMemoryAttendanceRepository()
        self.assistant_repo = InMemoryAssistantRepository()
        self.coordinator_repo = InMemoryCoordinatorRepository()
        self.clock = FakeClock(datetime(2026, 10, 5, 9, 50))
        self.uow = _SpyUnitOfWork()

        self.assistant_repo.save(_assistant("A-DUTY"))
        self.assistant_repo.save(_assistant("A-OFF"))
        inactive = _assistant("A-INACTIVE")
        inactive.resign()
        self.assistant_repo.save(inactive)
        self.coordinator_repo.save(Coordinator("C-LAB1", "Jorge", CoordinatorRole.LAB_COORDINATOR, "LAB-1"))
        self.coordinator_repo.save(Coordinator("C-LAB2", "Ana", CoordinatorRole.LAB_COORDINATOR, "LAB-2"))
        self.coordinator_repo.save(Coordinator("C-SUP", "Sofia", CoordinatorRole.SUPPORT_COORDINATOR, None))
        self.shift_repo.save(Shift("SH-1", "LAB-1", "A-DUTY", TimeSlot(self.MONDAY, time(8, 0), time(12, 0))))

        self.use_case = ManageReservationUseCase(
            reservation_repo=self.reservation_repo,
            shift_repo=self.shift_repo,
            attendance_repo=self.attendance_repo,
            assistant_repo=self.assistant_repo,
            coordinator_repo=self.coordinator_repo,
            clock_port=self.clock,
            uow=self.uow,
        )

    def _add_reservation(self, res_id: str = "RES-1", student_id: str = "STU-1") -> Reservation:
        res = Reservation(
            res_id,
            "LAB-1",
            "M-1",
            student_id,
            TimeSlot(self.MONDAY, time(10, 0), time(12, 0)),
            created_at=datetime(2026, 10, 4, 10, 0),
        )
        self.reservation_repo.insert(res)
        return res

    def test_check_in_authorization_and_early_window(self) -> None:
        self._add_reservation("RES-1")
        # Unauthorized actors cannot check in
        for actor in ("STU-1", "STU-OTHER", "A-OFF", "A-INACTIVE", "C-LAB2", "NOBODY"):
            with self.subTest(actor=actor), self.assertRaises(AuthorizationError):
                self.use_case.check_in(CheckInReservationCommand("RES-1", actor))

        # Too early (>15 min before 10:00)
        self.clock.set_time(datetime(2026, 10, 5, 9, 44))
        with self.assertRaises(StateConflictError):
            self.use_case.check_in(CheckInReservationCommand("RES-1", "A-DUTY"))

        # Authorized on-duty assistant checks in within window
        self.clock.set_time(datetime(2026, 10, 5, 9, 50))
        checked = self.use_case.check_in(CheckInReservationCommand("RES-1", "A-DUTY")).reservation
        self.assertEqual(checked.status, ReservationStatus.CHECKED_IN)
        self.assertEqual(self.uow.rolled_back, 1)
        self.assertEqual(self.uow.committed, 1)

    def test_cancel_and_complete_authorization(self) -> None:
        self._add_reservation("RES-CANCEL", student_id="STU-1")
        for actor in ("STU-OTHER", "A-OFF", "A-INACTIVE", "C-LAB2"):
            with self.subTest(cancel_actor=actor), self.assertRaises(AuthorizationError):
                self.use_case.cancel(CancelReservationCommand("RES-CANCEL", actor))
        cancelled = self.use_case.cancel(CancelReservationCommand("RES-CANCEL", "STU-1")).reservation
        self.assertEqual(cancelled.status, ReservationStatus.CANCELLED_BY_STUDENT)

        self._add_reservation("RES-COMP", student_id="STU-1")
        self.use_case.check_in(CheckInReservationCommand("RES-COMP", "C-LAB1"))
        for actor in ("STU-OTHER", "A-OFF", "C-LAB2"):
            with self.subTest(complete_actor=actor), self.assertRaises(AuthorizationError):
                self.use_case.complete(CompleteReservationCommand("RES-COMP", actor))
        completed = self.use_case.complete(CompleteReservationCommand("RES-COMP", "C-SUP")).reservation
        self.assertEqual(completed.status, ReservationStatus.COMPLETED)

    def test_in_memory_insert_rejects_duplicate_id(self) -> None:
        self._add_reservation("RES-DUP")
        with self.assertRaises(StateConflictError):
            self._add_reservation("RES-DUP")
