"""Application layer command and result DTOs."""

from dataclasses import dataclass
from datetime import date, datetime, time

from compulab.domain.entities import AttendanceRecord, Machine, MonthlyClosure, Reservation, Shift
from compulab.domain.ports import ExportedPayrollArtifact


@dataclass(frozen=True)
class AssignShiftCommand:
    """Command to assign an assistant to a laboratory shift."""

    shift_id: str
    coordinator_id: str
    lab_id: str
    assistant_id: str
    day_date: date
    start_time: time
    end_time: time
    assistant_accepted_override: bool = False


@dataclass(frozen=True)
class AssignShiftResult:
    """Result of assigning a shift."""

    shift: Shift


@dataclass(frozen=True)
class ReserveMachineCommand:
    """Command for a student to reserve a laboratory machine."""

    reservation_id: str
    lab_id: str
    machine_id: str
    student_id: str
    day_date: date
    start_time: time
    end_time: time


@dataclass(frozen=True)
class ReserveMachineResult:
    """Result of creating a machine reservation."""

    reservation: Reservation


@dataclass(frozen=True)
class CheckInReservationCommand:
    """Command to check a student in for an active reservation."""

    reservation_id: str
    actor_id: str


@dataclass(frozen=True)
class CancelReservationCommand:
    """Command to cancel an active reservation."""

    reservation_id: str
    actor_id: str


@dataclass(frozen=True)
class CompleteReservationCommand:
    """Command to mark a checked-in reservation as completed."""

    reservation_id: str
    actor_id: str


@dataclass(frozen=True)
class ManageReservationResult:
    """Result of a reservation lifecycle transition."""

    reservation: Reservation


@dataclass(frozen=True)
class ReleaseNoShowResult:
    """Summary of automatic no-show reservation releases."""

    released_reservation_ids: tuple[str, ...]
    released_count: int


@dataclass(frozen=True)
class MarkUncoveredShiftsResult:
    """Summary of shifts marked UNCOVERED and reservations cancelled because of them."""

    uncovered_shift_ids: tuple[str, ...]
    cancelled_reservation_ids: tuple[str, ...]


@dataclass(frozen=True)
class ChangeMachineStatusCommand:
    """Command to take a workstation out of service or record that it was repaired.

    ``actor_id`` is the assistant or coordinator performing the change.
    """

    machine_id: str
    actor_id: str


@dataclass(frozen=True)
class ChangeMachineStatusResult:
    """Machine after the change and reservations cancelled because of it."""

    machine: Machine
    cancelled_reservation_ids: tuple[str, ...]


@dataclass(frozen=True)
class CheckInCommand:
    """Command for an assistant to clock in to one of their shifts."""

    record_id: str
    assistant_id: str
    shift_id: str


@dataclass(frozen=True)
class CheckOutCommand:
    """Command for an assistant to clock out; ``shift_id`` narrows the open record."""

    assistant_id: str
    shift_id: str | None = None


@dataclass(frozen=True)
class AdminCloseAttendanceCommand:
    """Command for a coordinator to administratively close a forgotten open attendance record."""

    record_id: str
    coordinator_id: str
    check_out_time: datetime
    reason: str


@dataclass(frozen=True)
class RecordAttendanceResult:
    """Attendance record created (check-in) or closed (check-out)."""

    record: AttendanceRecord


@dataclass(frozen=True)
class CloseMonthCommand:
    """Command to execute monthly payroll consolidation and closure."""

    year: int
    month: int
    coordinator_id: str


@dataclass(frozen=True)
class CloseMonthResult:
    """Result of closing a monthly payroll period."""

    closure: MonthlyClosure
    export_artifact: ExportedPayrollArtifact
