"""In-memory repository implementations for all domain repository ports."""

from datetime import date, datetime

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
from compulab.domain.exceptions import StateConflictError
from compulab.domain.value_objects import (
    AssistantStatus,
    CoordinatorRole,
    ReservationStatus,
    ShiftStatus,
    TariffPolicy,
)


class InMemoryCoordinatorRepository:
    """In-memory store for Coordinator entities."""

    def __init__(self) -> None:
        self._items: dict[str, Coordinator] = {}

    def get_by_id(self, coordinator_id: str) -> Coordinator | None:
        return self._items.get(coordinator_id)

    def list_by_role(self, role: CoordinatorRole) -> list[Coordinator]:
        return [c for c in self._items.values() if c.role == role]

    def save(self, coordinator: Coordinator) -> None:
        self._items[coordinator.coordinator_id] = coordinator


class InMemoryLaboratoryRepository:
    """In-memory store for Laboratory entities."""

    def __init__(self) -> None:
        self._items: dict[str, Laboratory] = {}

    def get_by_id(self, lab_id: str) -> Laboratory | None:
        return self._items.get(lab_id)

    def list_all(self) -> list[Laboratory]:
        return list(self._items.values())

    def save(self, laboratory: Laboratory) -> None:
        self._items[laboratory.lab_id] = laboratory


class InMemoryAssistantRepository:
    """In-memory store for Assistant entities."""

    def __init__(self) -> None:
        self._items: dict[str, Assistant] = {}

    def get_by_id(self, assistant_id: str) -> Assistant | None:
        return self._items.get(assistant_id)

    def list_active(self) -> list[Assistant]:
        return [a for a in self._items.values() if a.status == AssistantStatus.ACTIVE]

    def list_all(self) -> list[Assistant]:
        return list(self._items.values())

    def save(self, assistant: Assistant) -> None:
        self._items[assistant.assistant_id] = assistant


class InMemoryShiftRepository:
    """In-memory store for Shift entities."""

    def __init__(self) -> None:
        self._items: dict[str, Shift] = {}

    def get_by_id(self, shift_id: str) -> Shift | None:
        return self._items.get(shift_id)

    def list_by_lab_and_date(self, lab_id: str, day_date: date) -> list[Shift]:
        return [
            s
            for s in self._items.values()
            if s.lab_id == lab_id and s.slot.day_date == day_date
        ]

    def list_by_assistant_and_week(
        self, assistant_id: str, iso_year: int, iso_week: int
    ) -> list[Shift]:
        return [
            s
            for s in self._items.values()
            if s.assistant_id == assistant_id and s.slot.iso_week() == (iso_year, iso_week)
        ]

    def list_scheduled_ended_by(self, moment: datetime) -> list[Shift]:
        return sorted(
            (
                s
                for s in self._items.values()
                if s.status == ShiftStatus.SCHEDULED and s.slot.end_datetime() <= moment
            ),
            key=lambda s: (s.slot.end_datetime(), s.shift_id),
        )

    def save(self, shift: Shift) -> None:
        self._items[shift.shift_id] = shift

    def insert(self, shift: Shift) -> None:
        if shift.shift_id in self._items:
            raise StateConflictError(f"Shift {shift.shift_id} already exists.")
        self._items[shift.shift_id] = shift


class InMemoryMachineRepository:
    """In-memory store for Machine entities."""

    def __init__(self) -> None:
        self._items: dict[str, Machine] = {}

    def get_by_id(self, machine_id: str) -> Machine | None:
        return self._items.get(machine_id)

    def list_by_lab(self, lab_id: str) -> list[Machine]:
        return [m for m in self._items.values() if m.lab_id == lab_id]

    def save(self, machine: Machine) -> None:
        self._items[machine.machine_id] = machine


class InMemoryReservationRepository:
    """In-memory store for Reservation entities."""

    def __init__(self) -> None:
        self._items: dict[str, Reservation] = {}

    def get_by_id(self, reservation_id: str) -> Reservation | None:
        return self._items.get(reservation_id)

    def list_by_machine_and_date(self, machine_id: str, day_date: date) -> list[Reservation]:
        return [
            r
            for r in self._items.values()
            if r.machine_id == machine_id and r.slot.day_date == day_date
        ]

    def list_by_student(self, student_id: str) -> list[Reservation]:
        return [r for r in self._items.values() if r.student_id == student_id]

    def list_active_before(self, cutoff: datetime) -> list[Reservation]:
        return [
            r
            for r in self._items.values()
            if r.status == ReservationStatus.ACTIVE and r.slot.start_datetime() < cutoff
        ]

    def list_all(self) -> list[Reservation]:
        return list(self._items.values())

    def save(self, reservation: Reservation) -> None:
        self._items[reservation.reservation_id] = reservation

    def insert(self, reservation: Reservation) -> None:
        if reservation.reservation_id in self._items:
            raise StateConflictError(f"Reservation {reservation.reservation_id} already exists.")
        self._items[reservation.reservation_id] = reservation


class InMemoryAttendanceRepository:
    """In-memory store for AttendanceRecord entities."""

    def __init__(self) -> None:
        self._items: dict[str, AttendanceRecord] = {}

    def get_by_id(self, record_id: str) -> AttendanceRecord | None:
        return self._items.get(record_id)

    def list_by_month(self, year: int, month: int) -> list[AttendanceRecord]:
        return [
            r
            for r in self._items.values()
            if r.check_in.year == year and r.check_in.month == month
        ]

    def list_by_assistant(self, assistant_id: str) -> list[AttendanceRecord]:
        return [r for r in self._items.values() if r.assistant_id == assistant_id]

    def save(self, record: AttendanceRecord) -> None:
        self._items[record.record_id] = record

    def insert(self, record: AttendanceRecord) -> None:
        if record.record_id in self._items:
            raise StateConflictError(f"AttendanceRecord {record.record_id} already exists.")
        self._items[record.record_id] = record


class InMemoryTariffPolicyRepository:
    """In-memory store for TariffPolicy value objects."""

    def __init__(self) -> None:
        self._items: dict[str, TariffPolicy] = {}

    def get_effective_for(self, target_date: date) -> TariffPolicy | None:
        eligible = [p for p in self._items.values() if p.effective_from <= target_date]
        if not eligible:
            return None
        return max(eligible, key=lambda p: p.effective_from)

    def save(self, policy: TariffPolicy) -> None:
        self._items[policy.policy_id] = policy


class InMemoryMonthlyClosureRepository:
    """In-memory store for immutable MonthlyClosure aggregates."""

    def __init__(self) -> None:
        self._items: dict[tuple[int, int], MonthlyClosure] = {}

    def get_by_month(self, year: int, month: int) -> MonthlyClosure | None:
        return self._items.get((year, month))

    def save(self, closure: MonthlyClosure) -> None:
        self._items[(closure.year, closure.month)] = closure
