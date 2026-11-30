"""Stateless domain services coordinating multi-entity business rules."""

from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import datetime
from decimal import Decimal

from .entities import (
    Assistant,
    AttendanceRecord,
    Coordinator,
    Laboratory,
    Machine,
    MonthlyPayrollLine,
    Reservation,
    Shift,
)
from .exceptions import (
    AvailabilityRejectedError,
    InvariantViolationError,
    LabClosedError,
    MonthClosureError,
    OverlapError,
    ReservationLimitError,
    WeeklyCapExceededError,
)
from .value_objects import (
    Money,
    ReservationStatus,
    ShiftStatus,
    TariffPolicy,
    TimeSlot,
)


class ShiftAssignmentDomainService:
    """Enforces shift scheduling invariants across labs and assistants."""

    def assign_shift(
        self,
        coordinator: Coordinator,
        lab: Laboratory,
        assistant: Assistant,
        slot: TimeSlot,
        lab_shifts_on_day: Sequence[Shift],
        assistant_shifts_in_week: Sequence[Shift],
        shift_id: str,
        assistant_accepted_override: bool = False,
    ) -> Shift:
        """Validate all shift assignment rules and return a newly scheduled Shift."""
        coordinator.assert_can_manage_lab(lab.lab_id)
        assistant.assert_active()

        for existing in lab_shifts_on_day:
            if (
                existing.status == ShiftStatus.SCHEDULED
                and existing.lab_id == lab.lab_id
                and existing.overlaps_with(slot)
            ):
                raise OverlapError(
                    f"Lab {lab.lab_id} already has an overlapping scheduled shift ({existing.shift_id})."
                )

        target_week = slot.iso_week()
        weekly_assigned_hours = Decimal("0")
        for existing in assistant_shifts_in_week:
            if existing.status == ShiftStatus.SCHEDULED and existing.overlaps_with(slot):
                raise OverlapError(
                    f"Assistant {assistant.assistant_id} already has an overlapping shift "
                    f"({existing.shift_id}) in lab {existing.lab_id}."
                )
            if (
                existing.status in (ShiftStatus.SCHEDULED, ShiftStatus.COMPLETED)
                and existing.slot.iso_week() == target_week
            ):
                weekly_assigned_hours += existing.duration_hours()

        if weekly_assigned_hours + slot.duration_hours() > assistant.weekly_hours_cap:
            raise WeeklyCapExceededError(
                f"Assigning {slot.duration_hours()}h would exceed assistant "
                f"{assistant.assistant_id}'s weekly cap of {assistant.weekly_hours_cap}h."
            )

        is_declared_available = assistant.is_available_for(lab.lab_id, slot)
        if not is_declared_available and not assistant_accepted_override:
            raise AvailabilityRejectedError(
                f"Slot {slot} is outside assistant {assistant.assistant_id}'s declared availability."
            )

        return Shift(
            shift_id=shift_id,
            lab_id=lab.lab_id,
            assistant_id=assistant.assistant_id,
            slot=slot,
            status=ShiftStatus.SCHEDULED,
            accepted_outside_availability=not is_declared_available,
        )


class MachineReservationDomainService:
    """Enforces student machine reservation rules and limits."""

    MAX_WEEKLY_RESERVATION_HOURS = Decimal("6")

    def reserve_machine(
        self,
        reservation_id: str,
        lab: Laboratory,
        machine: Machine,
        student_id: str,
        slot: TimeSlot,
        now: datetime,
        lab_shifts_on_day: Sequence[Shift],
        machine_reservations_on_day: Sequence[Reservation],
        student_reservations: Sequence[Reservation],
    ) -> Reservation:
        """Validate reservation invariants and return a newly active Reservation."""
        if slot.start_datetime() < now:
            raise InvariantViolationError("Cannot create a reservation in the past.")

        if machine.lab_id != lab.lab_id:
            raise InvariantViolationError(
                f"Machine {machine.machine_id} does not belong to lab {lab.lab_id}."
            )
        machine.assert_in_service()

        if not self._is_lab_open_during(lab.lab_id, slot, lab_shifts_on_day):
            raise LabClosedError(
                f"Lab {lab.lab_id} does not have scheduled shifts covering {slot}."
            )

        for existing in machine_reservations_on_day:
            if existing.is_occupying() and existing.slot.overlaps_with(slot):
                raise OverlapError(
                    f"Machine {machine.machine_id} is already reserved during {slot}."
                )

        if any(existing.is_occupying() for existing in student_reservations):
            raise ReservationLimitError(
                f"Student {student_id} already has an active or checked-in reservation."
            )

        target_week = slot.iso_week()
        weekly_hours = sum(
            (
                existing.slot.duration_hours()
                for existing in student_reservations
                if existing.counts_toward_weekly_limit()
                and existing.slot.iso_week() == target_week
            ),
            Decimal("0"),
        )
        if weekly_hours + slot.duration_hours() > self.MAX_WEEKLY_RESERVATION_HOURS:
            raise ReservationLimitError(
                f"Student {student_id} would exceed weekly limit of "
                f"{self.MAX_WEEKLY_RESERVATION_HOURS}h ({weekly_hours}h + {slot.duration_hours()}h)."
            )

        return Reservation(
            reservation_id=reservation_id,
            lab_id=lab.lab_id,
            machine_id=machine.machine_id,
            student_id=student_id,
            slot=slot,
            status=ReservationStatus.ACTIVE,
            created_at=now,
        )

    @staticmethod
    def _is_lab_open_during(lab_id: str, slot: TimeSlot, shifts: Sequence[Shift]) -> bool:
        """Return True if the lab's scheduled shifts cover the whole slot with no gaps."""
        return is_slot_covered(lab_id, slot, shifts, (ShiftStatus.SCHEDULED,))


def is_slot_covered(
    lab_id: str,
    slot: TimeSlot,
    shifts: Sequence[Shift],
    statuses: tuple[ShiftStatus, ...] = (ShiftStatus.SCHEDULED,),
) -> bool:
    """Return True if the lab's shifts in ``statuses`` cover the whole slot with no gaps."""
    covered_until = slot.start_time
    for shift in sorted(
        (
            s
            for s in shifts
            if s.status in statuses
            and s.lab_id == lab_id
            and s.slot.day_date == slot.day_date
        ),
        key=lambda s: s.slot.start_time,
    ):
        if shift.slot.start_time > covered_until:
            break
        if shift.slot.end_time > covered_until:
            covered_until = shift.slot.end_time
    return covered_until >= slot.end_time


class PayrollConsolidationDomainService:
    """Consolidates monthly assistant attendance into capped payroll lines."""

    def consolidate_month(
        self,
        year: int,
        month: int,
        assistants: Sequence[Assistant],
        attendance_records: Sequence[AttendanceRecord],
        tariff_policy: TariffPolicy,
        shifts_by_id: Mapping[str, Shift] | None = None,
        prior_week_records: Sequence[AttendanceRecord] = (),
    ) -> tuple[tuple[MonthlyPayrollLine, ...], Money, Decimal]:
        """Compute monthly payroll lines and totals from closed attendance records.

        Surcharge follows the scheduled shift's start (looked up in shifts_by_id);
        paid hours are the actual check-in/check-out hours. prior_week_records are
        previous-month records of ISO weeks that continue into this month: they
        consume the weekly cap first but are not paid here. shifts_by_id=None is
        only for legacy callers and falls back to the check-in time.
        """
        month_records = [
            record
            for record in attendance_records
            if record.check_in.year == year and record.check_in.month == month
        ]

        open_records = [record.record_id for record in month_records if not record.is_closed()]
        if open_records:
            raise MonthClosureError(
                f"Cannot close {year:04d}-{month:02d}: open attendance records exist ({', '.join(open_records)})."
            )

        assistants_by_id = {assistant.assistant_id: assistant for assistant in assistants}

        grouped_by_assistant_week: dict[str, dict[tuple[int, int], list[AttendanceRecord]]] = (
            defaultdict(lambda: defaultdict(list))
        )
        for record in month_records:
            if record.assistant_id not in assistants_by_id:
                raise MonthClosureError(
                    f"Missing assistant {record.assistant_id} for attendance record {record.record_id}."
                )
            if shifts_by_id is not None and record.shift_id not in shifts_by_id:
                raise MonthClosureError(
                    f"Missing shift {record.shift_id} for attendance record {record.record_id}."
                )
            grouped_by_assistant_week[record.assistant_id][record.iso_week()].append(record)

        prior_hours = self._prior_week_hours(year, month, prior_week_records, grouped_by_assistant_week)

        currency = tariff_policy.rate_cat_a.currency
        total_payout = Money(Decimal("0.00"), currency)
        total_excess_hours = Decimal("0")
        lines: list[MonthlyPayrollLine] = []

        for assistant_id in sorted(grouped_by_assistant_week):
            assistant = assistants_by_id[assistant_id]
            regular_hours = Decimal("0")
            surcharge_hours = Decimal("0")
            unpaid_excess_hours = Decimal("0")

            weeks = grouped_by_assistant_week[assistant_id]
            for iso_week in sorted(weeks):
                week_records = sorted(weeks[iso_week], key=lambda rec: rec.check_in)
                remaining_cap = max(
                    assistant.weekly_hours_cap - prior_hours.get((assistant_id, iso_week), Decimal("0")),
                    Decimal("0"),
                )

                for record in week_records:
                    worked = record.worked_hours()
                    paid = min(worked, remaining_cap) if remaining_cap > Decimal("0") else Decimal("0")
                    excess = worked - paid
                    remaining_cap -= paid

                    shift = shifts_by_id[record.shift_id] if shifts_by_id is not None else None
                    if record.qualifies_for_surcharge(shift):
                        surcharge_hours += paid
                    else:
                        regular_hours += paid
                    unpaid_excess_hours += excess

            base_rate = tariff_policy.rate_for(assistant.category)
            surcharge_rate = tariff_policy.surcharge_rate_for(assistant.category)
            regular_pay = tariff_policy.calculate_pay(
                regular_hours, assistant.category, is_surcharge=False
            )
            surcharge_pay = tariff_policy.calculate_pay(
                surcharge_hours, assistant.category, is_surcharge=True
            )
            line_total_pay = regular_pay.add(surcharge_pay)

            lines.append(
                MonthlyPayrollLine(
                    assistant_id=assistant.assistant_id,
                    assistant_name=assistant.full_name,
                    category=assistant.category,
                    regular_hours=regular_hours,
                    surcharge_hours=surcharge_hours,
                    unpaid_excess_hours=unpaid_excess_hours,
                    base_rate=base_rate,
                    surcharge_rate=surcharge_rate,
                    total_pay=line_total_pay,
                    student_id=assistant.student_id,
                )
            )
            total_payout = total_payout.add(line_total_pay)
            total_excess_hours += unpaid_excess_hours

        return (tuple(lines), total_payout, total_excess_hours)

    @staticmethod
    def _prior_week_hours(
        year: int,
        month: int,
        prior_week_records: Sequence[AttendanceRecord],
        current_weeks: Mapping[str, Mapping[tuple[int, int], list[AttendanceRecord]]],
    ) -> dict[tuple[str, tuple[int, int]], Decimal]:
        """Sum hours worked before the month in weeks that continue into it."""
        month_start = datetime(year, month, 1)
        hours: dict[tuple[str, tuple[int, int]], Decimal] = defaultdict(Decimal)
        for record in prior_week_records:
            if record.check_in >= month_start:
                continue
            week = record.iso_week()
            if week not in current_weeks.get(record.assistant_id, {}):
                continue
            if not record.is_closed():
                raise MonthClosureError(
                    f"Cannot close {year:04d}-{month:02d}: attendance record {record.record_id} "
                    "from the previous month is still open."
                )
            hours[(record.assistant_id, week)] += record.worked_hours()
        return hours
