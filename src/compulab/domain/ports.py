"""Domain ports (typing.Protocol interfaces) for external dependencies."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime
from typing import ContextManager, Protocol

from .entities import (
    Assistant,
    AttendanceRecord,
    Coordinator,
    Laboratory,
    Machine,
    MonthlyClosure,
    MonthlyPayrollLine,
    Reservation,
    Shift,
)
from .value_objects import CoordinatorRole, Money, TariffPolicy


@dataclass(frozen=True)
class ExportedPayrollArtifact:
    """Result returned by BecasFileExportPort when exporting monthly payroll."""

    reference: str
    filename: str
    content: str
    content_type: str = "text/csv"


@dataclass(frozen=True)
class StudentProfile:
    """Student identity entry provided by the institutional directory."""

    student_id: str
    full_name: str
    email: str
    active: bool = True


class ClockPort(Protocol):
    """Port providing current wall-clock timestamps."""

    def now(self) -> datetime: ...


class NotificationPort(Protocol):
    """Port for sending notifications to coordinators, assistants, or students."""

    def notify(self, recipient_id: str, subject: str, body: str) -> None: ...


class BecasFileExportPort(Protocol):
    """Port for generating the monthly payroll export artifact for Becas."""

    def export_monthly_payroll(
        self,
        year: int,
        month: int,
        lines: tuple[MonthlyPayrollLine, ...],
        total_payout: Money,
    ) -> ExportedPayrollArtifact: ...


class IdentityDirectoryPort(Protocol):
    """Port for verifying institutional student identities."""

    def get_student(self, student_id: str) -> StudentProfile | None: ...


class CoordinatorRepository(Protocol):
    """Repository port for Coordinator entities."""

    def get_by_id(self, coordinator_id: str) -> Coordinator | None: ...

    def list_by_role(self, role: CoordinatorRole) -> list[Coordinator]: ...

    def save(self, coordinator: Coordinator) -> None: ...


class LaboratoryRepository(Protocol):
    """Repository port for Laboratory entities."""

    def get_by_id(self, lab_id: str) -> Laboratory | None: ...

    def list_all(self) -> list[Laboratory]: ...

    def save(self, laboratory: Laboratory) -> None: ...


class AssistantRepository(Protocol):
    """Repository port for Assistant entities."""

    def get_by_id(self, assistant_id: str) -> Assistant | None: ...

    def list_active(self) -> list[Assistant]: ...

    def list_all(self) -> list[Assistant]: ...

    def save(self, assistant: Assistant) -> None: ...


class ShiftRepository(Protocol):
    """Repository port for Shift entities."""

    def get_by_id(self, shift_id: str) -> Shift | None: ...

    def list_by_lab_and_date(self, lab_id: str, day_date: date) -> list[Shift]: ...

    def list_by_assistant_and_week(
        self, assistant_id: str, iso_year: int, iso_week: int
    ) -> list[Shift]: ...

    def list_scheduled_ended_by(self, moment: datetime) -> list[Shift]:
        """SCHEDULED shifts whose end is at or before ``moment`` (oldest first)."""
        ...

    def save(self, shift: Shift) -> None: ...


class MachineRepository(Protocol):
    """Repository port for Machine entities."""

    def get_by_id(self, machine_id: str) -> Machine | None: ...

    def list_by_lab(self, lab_id: str) -> list[Machine]: ...

    def save(self, machine: Machine) -> None: ...


class ReservationRepository(Protocol):
    """Repository port for Reservation entities."""

    def get_by_id(self, reservation_id: str) -> Reservation | None: ...

    def list_by_machine_and_date(self, machine_id: str, day_date: date) -> list[Reservation]: ...

    def list_by_student(self, student_id: str) -> list[Reservation]: ...

    def list_active_before(self, cutoff: datetime) -> list[Reservation]: ...

    def list_all(self) -> list[Reservation]: ...

    def save(self, reservation: Reservation) -> None: ...


class AttendanceRepository(Protocol):
    """Repository port for AttendanceRecord entities."""

    def get_by_id(self, record_id: str) -> AttendanceRecord | None: ...

    def list_by_month(self, year: int, month: int) -> list[AttendanceRecord]: ...

    def list_by_assistant(self, assistant_id: str) -> list[AttendanceRecord]: ...

    def save(self, record: AttendanceRecord) -> None: ...


class TariffPolicyRepository(Protocol):
    """Repository port for TariffPolicy value objects."""

    def get_effective_for(self, target_date: date) -> TariffPolicy | None: ...

    def save(self, policy: TariffPolicy) -> None: ...


class MonthlyClosureRepository(Protocol):
    """Repository port for immutable MonthlyClosure aggregates."""

    def get_by_month(self, year: int, month: int) -> MonthlyClosure | None: ...

    def save(self, closure: MonthlyClosure) -> None: ...


class UnitOfWork(Protocol):
    """Port for grouping multiple repository mutations in an atomic transaction."""

    def transaction(self) -> ContextManager[None]: ...


class NoOpUnitOfWork:
    """Default UnitOfWork used when a repository backend manages its own autocommit."""

    @contextmanager
    def transaction(self) -> Iterator[None]:
        yield
