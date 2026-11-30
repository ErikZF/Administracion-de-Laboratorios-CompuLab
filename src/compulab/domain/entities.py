"""Domain entities with invariant enforcement and rich behavior for CompuLab."""

from datetime import datetime, time, timedelta
from decimal import Decimal

from .exceptions import (
    AuthorizationError,
    InactiveAssistantError,
    InvariantViolationError,
    MachineUnavailableError,
    StateConflictError,
)
from .value_objects import (
    AssistantCategory,
    AssistantStatus,
    AvailabilityBlock,
    CoordinatorRole,
    MachineStatus,
    Money,
    ReservationStatus,
    ShiftStatus,
    TariffPolicy,
    TimeSlot,
    _require_non_empty,
    _to_decimal,
)


class Coordinator:
    """Coordinator authorized to manage a lab or oversee support operations."""

    def __init__(
        self,
        coordinator_id: str,
        full_name: str,
        role: CoordinatorRole,
        assigned_lab_id: str | None = None,
        email: str = "",
    ) -> None:
        cleaned_id = _require_non_empty(coordinator_id, "coordinator_id")
        cleaned_name = _require_non_empty(full_name, "full_name")
        if not isinstance(role, CoordinatorRole):
            raise InvariantViolationError("role must be a CoordinatorRole.")
        if not isinstance(email, str):
            raise InvariantViolationError("email must be a string.")

        if role == CoordinatorRole.LAB_COORDINATOR:
            cleaned_lab = _require_non_empty(assigned_lab_id or "", "assigned_lab_id")
        elif role == CoordinatorRole.SUPPORT_COORDINATOR:
            if assigned_lab_id is not None:
                raise InvariantViolationError(
                    "SUPPORT_COORDINATOR must have assigned_lab_id set to None."
                )
            cleaned_lab = None
        else:
            raise InvariantViolationError(f"Unsupported coordinator role: {role!r}")

        self._coordinator_id = cleaned_id
        self._full_name = cleaned_name
        self._role = role
        self._assigned_lab_id = cleaned_lab
        self._email = email.strip()

    @property
    def coordinator_id(self) -> str:
        return self._coordinator_id

    @property
    def full_name(self) -> str:
        return self._full_name

    @property
    def role(self) -> CoordinatorRole:
        return self._role

    @property
    def assigned_lab_id(self) -> str | None:
        return self._assigned_lab_id

    @property
    def email(self) -> str:
        return self._email

    def assert_can_manage_lab(self, lab_id: str) -> None:
        """Ensure coordinator is authorized to manage the target laboratory."""
        cleaned_lab = _require_non_empty(lab_id, "lab_id")
        if self._role == CoordinatorRole.SUPPORT_COORDINATOR:
            return
        if self._assigned_lab_id != cleaned_lab:
            raise AuthorizationError(
                f"Coordinator {self._coordinator_id} cannot manage lab {cleaned_lab}."
            )


class Laboratory:
    """Computer laboratory entity."""

    def __init__(self, lab_id: str, name: str, campus: str, total_machines: int) -> None:
        cleaned_id = _require_non_empty(lab_id, "lab_id")
        cleaned_name = _require_non_empty(name, "name")
        cleaned_campus = _require_non_empty(campus, "campus")
        if isinstance(total_machines, bool) or not isinstance(total_machines, int) or total_machines <= 0:
            raise InvariantViolationError("total_machines must be a positive integer.")
        self._lab_id = cleaned_id
        self._name = cleaned_name
        self._campus = cleaned_campus
        self._total_machines = total_machines

    @property
    def lab_id(self) -> str:
        return self._lab_id

    @property
    def name(self) -> str:
        return self._name

    @property
    def campus(self) -> str:
        return self._campus

    @property
    def total_machines(self) -> int:
        return self._total_machines


class Assistant:
    """Student assistant entity with weekly cap and declared availability."""

    def __init__(
        self,
        assistant_id: str,
        student_id: str,
        full_name: str,
        category: AssistantCategory,
        weekly_hours_cap: Decimal | int | str,
        status: AssistantStatus = AssistantStatus.ACTIVE,
        availability: tuple[AvailabilityBlock, ...] = (),
        email: str = "",
    ) -> None:
        cleaned_id = _require_non_empty(assistant_id, "assistant_id")
        cleaned_student = _require_non_empty(student_id, "student_id")
        cleaned_name = _require_non_empty(full_name, "full_name")
        if not isinstance(category, AssistantCategory):
            raise InvariantViolationError("category must be an AssistantCategory.")
        if not isinstance(status, AssistantStatus):
            raise InvariantViolationError("status must be an AssistantStatus.")
        if not isinstance(email, str):
            raise InvariantViolationError("email must be a string.")
        dec_cap = _to_decimal(weekly_hours_cap, "weekly_hours_cap")
        if dec_cap <= Decimal("0"):
            raise InvariantViolationError("weekly_hours_cap must be greater than zero.")
        if not isinstance(availability, tuple) or not all(
            isinstance(block, AvailabilityBlock) for block in availability
        ):
            raise InvariantViolationError("availability must be a tuple of AvailabilityBlock.")

        self._assistant_id = cleaned_id
        self._student_id = cleaned_student
        self._full_name = cleaned_name
        self._category = category
        self._weekly_hours_cap = dec_cap
        self._status = status
        self._availability = availability
        self._email = email.strip()

    @property
    def assistant_id(self) -> str:
        return self._assistant_id

    @property
    def student_id(self) -> str:
        return self._student_id

    @property
    def full_name(self) -> str:
        return self._full_name

    @property
    def category(self) -> AssistantCategory:
        return self._category

    @property
    def weekly_hours_cap(self) -> Decimal:
        return self._weekly_hours_cap

    @property
    def status(self) -> AssistantStatus:
        return self._status

    @property
    def availability(self) -> tuple[AvailabilityBlock, ...]:
        return self._availability

    @property
    def email(self) -> str:
        return self._email

    def assert_active(self) -> None:
        """Raise InactiveAssistantError if the assistant is not active."""
        if self._status != AssistantStatus.ACTIVE:
            raise InactiveAssistantError(
                f"Assistant {self._assistant_id} is not active (status={self._status.value})."
            )

    def is_available_for(self, lab_id: str, slot: TimeSlot) -> bool:
        """Return True if any availability block covers the given lab and slot."""
        return any(block.covers(lab_id, slot) for block in self._availability)

    def update_weekly_cap(self, new_cap: Decimal | int | str) -> None:
        """Update the assistant's weekly hours cap."""
        dec_cap = _to_decimal(new_cap, "new_cap")
        if dec_cap <= Decimal("0"):
            raise InvariantViolationError("weekly_hours_cap must be greater than zero.")
        self._weekly_hours_cap = dec_cap

    def resign(self) -> None:
        """Transition an active assistant to RESIGNED."""
        self.assert_active()
        self._status = AssistantStatus.RESIGNED

    def dismiss(self) -> None:
        """Transition an active assistant to DISMISSED."""
        self.assert_active()
        self._status = AssistantStatus.DISMISSED


class Shift:
    """Assigned laboratory shift for an assistant."""

    OPENING_TIME = time(7, 0)
    CLOSING_TIME = time(21, 0)

    def __init__(
        self,
        shift_id: str,
        lab_id: str,
        assistant_id: str,
        slot: TimeSlot,
        status: ShiftStatus = ShiftStatus.SCHEDULED,
        accepted_outside_availability: bool = False,
    ) -> None:
        cleaned_shift = _require_non_empty(shift_id, "shift_id")
        cleaned_lab = _require_non_empty(lab_id, "lab_id")
        cleaned_assistant = _require_non_empty(assistant_id, "assistant_id")
        if not isinstance(slot, TimeSlot):
            raise InvariantViolationError("slot must be a TimeSlot.")
        if not isinstance(status, ShiftStatus):
            raise InvariantViolationError("status must be a ShiftStatus.")
        if status == ShiftStatus.SCHEDULED and (
            slot.start_time < self.OPENING_TIME or slot.end_time > self.CLOSING_TIME
        ):
            raise InvariantViolationError(
                f"Shift slot {slot.start_time.strftime('%H:%M')}-{slot.end_time.strftime('%H:%M')} "
                f"must be within operating hours ({self.OPENING_TIME.strftime('%H:%M')}-"
                f"{self.CLOSING_TIME.strftime('%H:%M')})."
            )
        if not isinstance(accepted_outside_availability, bool):
            raise InvariantViolationError("accepted_outside_availability must be a bool.")

        self._shift_id = cleaned_shift
        self._lab_id = cleaned_lab
        self._assistant_id = cleaned_assistant
        self._slot = slot
        self._status = status
        self._accepted_outside_availability = accepted_outside_availability

    @property
    def shift_id(self) -> str:
        return self._shift_id

    @property
    def lab_id(self) -> str:
        return self._lab_id

    @property
    def assistant_id(self) -> str:
        return self._assistant_id

    @property
    def slot(self) -> TimeSlot:
        return self._slot

    @property
    def status(self) -> ShiftStatus:
        return self._status

    @property
    def accepted_outside_availability(self) -> bool:
        return self._accepted_outside_availability

    def overlaps_with(self, other_slot: TimeSlot) -> bool:
        """Return True if this shift's time slot overlaps with other_slot."""
        return self._slot.overlaps_with(other_slot)

    def duration_hours(self) -> Decimal:
        """Return shift duration in hours."""
        return self._slot.duration_hours()

    def qualifies_for_surcharge(self) -> bool:
        """Return True if shift starts at/after 18:00 or falls on a weekend."""
        return self._slot.starts_at_or_after_18() or self._slot.is_weekend()

    def mark_uncovered(self) -> None:
        """Mark a scheduled shift as uncovered."""
        if self._status != ShiftStatus.SCHEDULED:
            raise InvariantViolationError(
                f"Cannot mark shift {self._shift_id} uncovered from status {self._status.value}."
            )
        self._status = ShiftStatus.UNCOVERED

    def mark_completed(self) -> None:
        """Mark a scheduled shift as completed."""
        if self._status != ShiftStatus.SCHEDULED:
            raise InvariantViolationError(
                f"Cannot complete shift {self._shift_id} from status {self._status.value}."
            )
        self._status = ShiftStatus.COMPLETED


class Machine:
    """Workstation inside a laboratory."""

    def __init__(
        self,
        machine_id: str,
        lab_id: str,
        code: str,
        status: MachineStatus = MachineStatus.IN_SERVICE,
    ) -> None:
        cleaned_id = _require_non_empty(machine_id, "machine_id")
        cleaned_lab = _require_non_empty(lab_id, "lab_id")
        cleaned_code = _require_non_empty(code, "code")
        if not isinstance(status, MachineStatus):
            raise InvariantViolationError("status must be a MachineStatus.")
        self._machine_id = cleaned_id
        self._lab_id = cleaned_lab
        self._code = cleaned_code
        self._status = status

    @property
    def machine_id(self) -> str:
        return self._machine_id

    @property
    def lab_id(self) -> str:
        return self._lab_id

    @property
    def code(self) -> str:
        return self._code

    @property
    def status(self) -> MachineStatus:
        return self._status

    def assert_in_service(self) -> None:
        """Raise MachineUnavailableError if the machine is out of service."""
        if self._status != MachineStatus.IN_SERVICE:
            raise MachineUnavailableError(
                f"Machine {self._machine_id} ({self._code}) is {self._status.value}."
            )

    def mark_out_of_service(self) -> None:
        """Take machine out of service."""
        if self._status == MachineStatus.OUT_OF_SERVICE:
            raise StateConflictError(
                f"Machine {self._machine_id} is already OUT_OF_SERVICE."
            )
        self._status = MachineStatus.OUT_OF_SERVICE

    def mark_repaired(self) -> None:
        """Return machine to service."""
        if self._status == MachineStatus.IN_SERVICE:
            raise StateConflictError(
                f"Machine {self._machine_id} is already IN_SERVICE."
            )
        self._status = MachineStatus.IN_SERVICE


class Reservation:
    """Student reservation of a laboratory machine."""

    MAX_DURATION_HOURS = Decimal("2")
    NO_SHOW_GRACE_MINUTES = 15
    EARLY_CHECKIN_MINUTES = 15

    def __init__(
        self,
        reservation_id: str,
        lab_id: str,
        machine_id: str,
        student_id: str,
        slot: TimeSlot,
        status: ReservationStatus = ReservationStatus.ACTIVE,
        created_at: datetime | None = None,
    ) -> None:
        cleaned_id = _require_non_empty(reservation_id, "reservation_id")
        cleaned_lab = _require_non_empty(lab_id, "lab_id")
        cleaned_machine = _require_non_empty(machine_id, "machine_id")
        cleaned_student = _require_non_empty(student_id, "student_id")
        if not isinstance(slot, TimeSlot):
            raise InvariantViolationError("slot must be a TimeSlot.")
        if slot.duration_hours() > self.MAX_DURATION_HOURS:
            raise InvariantViolationError(
                f"Reservation duration {slot.duration_hours()}h exceeds maximum {self.MAX_DURATION_HOURS}h."
            )
        if not isinstance(status, ReservationStatus):
            raise InvariantViolationError("status must be a ReservationStatus.")
        if not isinstance(created_at, datetime):
            raise InvariantViolationError("created_at must be a valid datetime.")

        self._reservation_id = cleaned_id
        self._lab_id = cleaned_lab
        self._machine_id = cleaned_machine
        self._student_id = cleaned_student
        self._slot = slot
        self._status = status
        self._created_at = created_at

    @property
    def reservation_id(self) -> str:
        return self._reservation_id

    @property
    def lab_id(self) -> str:
        return self._lab_id

    @property
    def machine_id(self) -> str:
        return self._machine_id

    @property
    def student_id(self) -> str:
        return self._student_id

    @property
    def slot(self) -> TimeSlot:
        return self._slot

    @property
    def status(self) -> ReservationStatus:
        return self._status

    @property
    def created_at(self) -> datetime:
        return self._created_at

    def is_occupying(self) -> bool:
        """Return True if the reservation currently holds the machine."""
        return self._status in (ReservationStatus.ACTIVE, ReservationStatus.CHECKED_IN)

    def counts_toward_weekly_limit(self) -> bool:
        """Return True if the reservation counts toward the student's weekly 6h cap."""
        return self._status in (
            ReservationStatus.ACTIVE,
            ReservationStatus.CHECKED_IN,
            ReservationStatus.COMPLETED,
        )

    def check_in(self, now: datetime) -> None:
        """Check student in for an active reservation within the check-in window."""
        if not isinstance(now, datetime):
            raise InvariantViolationError("now must be a datetime.")
        if self._status != ReservationStatus.ACTIVE:
            raise InvariantViolationError(
                f"Cannot check in reservation {self._reservation_id} with status {self._status.value}."
            )
        earliest = self._slot.start_datetime() - timedelta(minutes=self.EARLY_CHECKIN_MINUTES)
        if now < earliest:
            raise StateConflictError(
                f"Cannot check in reservation {self._reservation_id} before "
                f"{earliest.strftime('%Y-%m-%d %H:%M')}."
            )
        if self.is_no_show(now):
            raise InvariantViolationError(
                f"Reservation {self._reservation_id} has exceeded the no-show grace period."
            )
        self._status = ReservationStatus.CHECKED_IN

    def is_no_show(self, now: datetime) -> bool:
        """Return True when active and current time is past start + 15 minutes."""
        if not isinstance(now, datetime):
            raise InvariantViolationError("now must be a datetime.")
        return (
            self._status == ReservationStatus.ACTIVE
            and now > self._slot.start_datetime() + timedelta(minutes=self.NO_SHOW_GRACE_MINUTES)
        )

    def release_no_show(self, now: datetime) -> None:
        """Release an active reservation whose no-show grace period has elapsed."""
        if not self.is_no_show(now):
            raise InvariantViolationError(
                f"Reservation {self._reservation_id} is not eligible for no-show release."
            )
        self._status = ReservationStatus.RELEASED_NO_SHOW

    def cancel_by_system(self) -> None:
        """Cancel an occupying reservation due to system action (e.g., machine breakdown)."""
        if not self.is_occupying():
            raise InvariantViolationError(
                f"Cannot system-cancel reservation {self._reservation_id} in status {self._status.value}."
            )
        self._status = ReservationStatus.CANCELLED_BY_SYSTEM

    def cancel_by_student(self) -> None:
        """Cancel an active reservation by student request."""
        if self._status != ReservationStatus.ACTIVE:
            raise InvariantViolationError(
                f"Cannot student-cancel reservation {self._reservation_id} in status {self._status.value}."
            )
        self._status = ReservationStatus.CANCELLED_BY_STUDENT

    def complete(self) -> None:
        """Mark a checked-in reservation as completed."""
        if self._status != ReservationStatus.CHECKED_IN:
            raise InvariantViolationError(
                f"Cannot complete reservation {self._reservation_id} in status {self._status.value}."
            )
        self._status = ReservationStatus.COMPLETED

    def duration_hours(self) -> Decimal:
        """Return duration of the reserved slot in hours."""
        return self._slot.duration_hours()


class AttendanceRecord:
    """Actual attendance check-in/check-out record for an assistant shift."""

    def __init__(
        self,
        record_id: str,
        shift_id: str,
        assistant_id: str,
        lab_id: str,
        check_in: datetime,
        check_out: datetime | None = None,
    ) -> None:
        cleaned_id = _require_non_empty(record_id, "record_id")
        cleaned_shift = _require_non_empty(shift_id, "shift_id")
        cleaned_assistant = _require_non_empty(assistant_id, "assistant_id")
        cleaned_lab = _require_non_empty(lab_id, "lab_id")
        if not isinstance(check_in, datetime):
            raise InvariantViolationError("check_in must be a valid datetime.")
        if check_out is not None:
            if not isinstance(check_out, datetime):
                raise InvariantViolationError("check_out must be a valid datetime.")
            if check_out <= check_in:
                raise InvariantViolationError("check_out must be strictly after check_in.")

        self._record_id = cleaned_id
        self._shift_id = cleaned_shift
        self._assistant_id = cleaned_assistant
        self._lab_id = cleaned_lab
        self._check_in = check_in
        self._check_out = check_out

    @property
    def record_id(self) -> str:
        return self._record_id

    @property
    def shift_id(self) -> str:
        return self._shift_id

    @property
    def assistant_id(self) -> str:
        return self._assistant_id

    @property
    def lab_id(self) -> str:
        return self._lab_id

    @property
    def check_in(self) -> datetime:
        return self._check_in

    @property
    def check_out(self) -> datetime | None:
        return self._check_out

    def is_closed(self) -> bool:
        """Return True if the attendance record has a recorded check_out."""
        return self._check_out is not None

    def close_attendance(self, check_out: datetime) -> None:
        """Close an open attendance record with a check_out timestamp."""
        if self._check_out is not None:
            raise InvariantViolationError(
                f"AttendanceRecord {self._record_id} is already closed."
            )
        if not isinstance(check_out, datetime):
            raise InvariantViolationError("check_out must be a valid datetime.")
        if check_out <= self._check_in:
            raise InvariantViolationError("check_out must be strictly after check_in.")
        self._check_out = check_out

    def worked_hours(self) -> Decimal:
        """Return actual worked hours once closed."""
        if self._check_out is None:
            raise InvariantViolationError(
                f"AttendanceRecord {self._record_id} is still open."
            )
        delta_seconds = int((self._check_out - self._check_in).total_seconds())
        return Decimal(delta_seconds) / Decimal(3600)

    def qualifies_for_surcharge(self, shift: Shift | None = None) -> bool:
        """Return True if the hours of this record are paid with surcharge.

        The rule follows the scheduled shift's start (18:00+ or weekend), so pass
        the record's shift. Without it the check-in time is used as a display-only
        approximation; payroll always passes the shift.
        """
        if shift is not None:
            if not isinstance(shift, Shift) or shift.shift_id != self._shift_id:
                raise InvariantViolationError(
                    f"AttendanceRecord {self._record_id} belongs to shift {self._shift_id}."
                )
            return shift.qualifies_for_surcharge()
        return self._check_in.time() >= time(18, 0) or self._check_in.weekday() >= 5

    def iso_week(self) -> tuple[int, int]:
        """Return (iso_year, iso_week) for the check-in date."""
        iso = self._check_in.date().isocalendar()
        return (iso.year, iso.week)


class MonthlyPayrollLine:
    """Immutable payroll line summarizing one assistant's consolidated monthly hours and pay."""

    def __init__(
        self,
        assistant_id: str,
        assistant_name: str,
        category: AssistantCategory,
        regular_hours: Decimal | int | str,
        surcharge_hours: Decimal | int | str,
        unpaid_excess_hours: Decimal | int | str,
        base_rate: Money,
        surcharge_rate: Money,
        total_pay: Money,
        student_id: str = "",
    ) -> None:
        cleaned_id = _require_non_empty(assistant_id, "assistant_id")
        cleaned_name = _require_non_empty(assistant_name, "assistant_name")
        if not isinstance(category, AssistantCategory):
            raise InvariantViolationError("category must be an AssistantCategory.")
        if not isinstance(student_id, str):
            raise InvariantViolationError("student_id must be a string.")

        dec_regular = _to_decimal(regular_hours, "regular_hours")
        dec_surcharge = _to_decimal(surcharge_hours, "surcharge_hours")
        dec_excess = _to_decimal(unpaid_excess_hours, "unpaid_excess_hours")
        if dec_regular < Decimal("0") or dec_surcharge < Decimal("0") or dec_excess < Decimal("0"):
            raise InvariantViolationError("Payroll hours cannot be negative.")
        if (
            not isinstance(base_rate, Money)
            or not isinstance(surcharge_rate, Money)
            or not isinstance(total_pay, Money)
        ):
            raise InvariantViolationError("Payroll rates and total_pay must be Money instances.")
        if not (base_rate.currency == surcharge_rate.currency == total_pay.currency):
            raise InvariantViolationError(
                "Payroll base_rate, surcharge_rate, and total_pay must share the same currency."
            )
        expected_amount = dec_regular * base_rate.amount + dec_surcharge * surcharge_rate.amount
        tolerance = Decimal("0.01") + Decimal("0.005") * dec_surcharge
        if abs(total_pay.amount - expected_amount) > tolerance:
            raise InvariantViolationError(
                f"Payroll line total_pay {total_pay.amount} does not match expected "
                f"calculation (~{expected_amount:.2f})."
            )

        self._assistant_id = cleaned_id
        self._assistant_name = cleaned_name
        self._category = category
        self._regular_hours = dec_regular
        self._surcharge_hours = dec_surcharge
        self._unpaid_excess_hours = dec_excess
        self._base_rate = base_rate
        self._surcharge_rate = surcharge_rate
        self._total_pay = total_pay
        self._student_id = student_id.strip()

    @property
    def assistant_id(self) -> str:
        return self._assistant_id

    @property
    def student_id(self) -> str:
        return self._student_id or self._assistant_id

    @property
    def assistant_name(self) -> str:
        return self._assistant_name

    @property
    def category(self) -> AssistantCategory:
        return self._category

    @property
    def regular_hours(self) -> Decimal:
        return self._regular_hours

    @property
    def surcharge_hours(self) -> Decimal:
        return self._surcharge_hours

    @property
    def unpaid_excess_hours(self) -> Decimal:
        return self._unpaid_excess_hours

    @property
    def base_rate(self) -> Money:
        return self._base_rate

    @property
    def surcharge_rate(self) -> Money:
        return self._surcharge_rate

    @property
    def total_pay(self) -> Money:
        return self._total_pay


class MonthlyClosure:
    """Immutable snapshot of a closed monthly payroll period."""

    def __init__(
        self,
        year: int,
        month: int,
        closed_at: datetime,
        closed_by: str,
        tariff_policy: TariffPolicy,
        lines: tuple[MonthlyPayrollLine, ...],
        total_payout: Money,
        total_excess_hours: Decimal | int | str,
        export_reference: str,
    ) -> None:
        if isinstance(year, bool) or not isinstance(year, int) or year < 2000:
            raise InvariantViolationError("year must be an integer >= 2000.")
        if isinstance(month, bool) or not isinstance(month, int) or not (1 <= month <= 12):
            raise InvariantViolationError("month must be an integer between 1 and 12.")
        if not isinstance(closed_at, datetime):
            raise InvariantViolationError("closed_at must be a valid datetime.")
        cleaned_closed_by = _require_non_empty(closed_by, "closed_by")
        if not isinstance(tariff_policy, TariffPolicy):
            raise InvariantViolationError("tariff_policy must be a TariffPolicy.")
        if not isinstance(lines, tuple) or not all(
            isinstance(line, MonthlyPayrollLine) for line in lines
        ):
            raise InvariantViolationError("lines must be a tuple of MonthlyPayrollLine.")
        if not isinstance(total_payout, Money):
            raise InvariantViolationError("total_payout must be a Money instance.")
        dec_excess = _to_decimal(total_excess_hours, "total_excess_hours")
        if dec_excess < Decimal("0"):
            raise InvariantViolationError("total_excess_hours cannot be negative.")
        cleaned_export_ref = _require_non_empty(export_reference, "export_reference")

        seen_assistants: set[str] = set()
        expected_payout_amount = Decimal("0.00")
        expected_excess_hours = Decimal("0")
        for line in lines:
            if line.assistant_id in seen_assistants:
                raise InvariantViolationError(
                    f"Duplicate assistant_id '{line.assistant_id}' in MonthlyClosure lines."
                )
            seen_assistants.add(line.assistant_id)
            if line.total_pay.currency != total_payout.currency:
                raise InvariantViolationError(
                    f"Payroll line currency '{line.total_pay.currency}' does not match "
                    f"closure total_payout currency '{total_payout.currency}'."
                )
            expected_payout_amount += line.total_pay.amount
            expected_excess_hours += line.unpaid_excess_hours

        if total_payout.amount != expected_payout_amount:
            raise InvariantViolationError(
                f"MonthlyClosure total_payout ({total_payout.amount}) does not match "
                f"sum of line payouts ({expected_payout_amount})."
            )
        if dec_excess != expected_excess_hours:
            raise InvariantViolationError(
                f"MonthlyClosure total_excess_hours ({dec_excess}) does not match "
                f"sum of line unpaid excess hours ({expected_excess_hours})."
            )

        self._year = year
        self._month = month
        self._closed_at = closed_at
        self._closed_by = cleaned_closed_by
        self._tariff_policy = tariff_policy
        self._lines = lines
        self._total_payout = total_payout
        self._total_excess_hours = dec_excess
        self._export_reference = cleaned_export_ref

    @property
    def year(self) -> int:
        return self._year

    @property
    def month(self) -> int:
        return self._month

    @property
    def closed_at(self) -> datetime:
        return self._closed_at

    @property
    def closed_by(self) -> str:
        return self._closed_by

    @property
    def tariff_policy(self) -> TariffPolicy:
        return self._tariff_policy

    @property
    def lines(self) -> tuple[MonthlyPayrollLine, ...]:
        return self._lines

    @property
    def total_payout(self) -> Money:
        return self._total_payout

    @property
    def total_excess_hours(self) -> Decimal:
        return self._total_excess_hours

    @property
    def export_reference(self) -> str:
        return self._export_reference
