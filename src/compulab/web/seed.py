"""Deterministic application container and seed state for CompuLab web demo."""

from dataclasses import dataclass, field
import logging
import random
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from compulab.application.use_cases import (
    AssignShiftUseCase,
    ChangeMachineStatusUseCase,
    CloseMonthUseCase,
    ManageReservationUseCase,
    MarkUncoveredShiftsUseCase,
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
    Reservation,
    Shift,
)
from compulab.domain.exceptions import DomainError
from compulab.domain.ports import (
    AssistantRepository,
    AttendanceRepository,
    BecasFileExportPort,
    ClockPort,
    CoordinatorRepository,
    ExportedPayrollArtifact,
    IdentityDirectoryPort,
    LaboratoryRepository,
    MachineRepository,
    MonthlyClosureRepository,
    NotificationPort,
    ReservationRepository,
    ShiftRepository,
    StudentProfile,
    TariffPolicyRepository,
    UnitOfWork,
)
from compulab.domain.services import ShiftAssignmentDomainService
from compulab.domain.value_objects import (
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
)
from compulab.infrastructure.directory import StaticIdentityDirectory
from compulab.infrastructure.exporters import CsvBecasFileExporter
from compulab.infrastructure.fake_clock import FakeClock, SystemClock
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
from compulab.infrastructure.notifications import InMemoryNotificationAdapter
from compulab.infrastructure.persistence import PersistenceStore, open_sqlite_store

logger = logging.getLogger("compulab.seed")

DEFAULT_INITIAL_TIME = datetime(2026, 11, 1, 8, 30)
DEFAULT_DB_PATH = Path(__file__).resolve().parents[3] / "data" / "compulab.db"


@dataclass
class AppContainer:
    """Wired CompuLab dependencies, repositories, adapters, and use cases."""

    coordinator_repo: CoordinatorRepository
    lab_repo: LaboratoryRepository
    assistant_repo: AssistantRepository
    shift_repo: ShiftRepository
    machine_repo: MachineRepository
    reservation_repo: ReservationRepository
    attendance_repo: AttendanceRepository
    tariff_policy_repo: TariffPolicyRepository
    closure_repo: MonthlyClosureRepository
    clock: ClockPort
    notifications: NotificationPort
    exporter: BecasFileExportPort
    identity_directory: IdentityDirectoryPort
    assign_shift_uc: AssignShiftUseCase
    reserve_machine_uc: ReserveMachineUseCase
    manage_reservation_uc: ManageReservationUseCase
    release_noshows_uc: ReleaseNoShowReservationsUseCase
    close_month_uc: CloseMonthUseCase
    mark_uncovered_uc: MarkUncoveredShiftsUseCase
    change_machine_status_uc: ChangeMachineStatusUseCase
    record_attendance_uc: RecordAttendanceUseCase
    students: tuple[StudentProfile, ...]
    known_shift_dates: set[date] = field(default_factory=set)
    known_attendance_months: set[tuple[int, int]] = field(default_factory=set)
    closed_months: list[tuple[int, int]] = field(default_factory=list)
    exported_artifacts: dict[tuple[int, int], ExportedPayrollArtifact] = field(default_factory=dict)
    # SqliteDatabase or PostgresDatabase (None for the pure in-memory container).
    db: Any = None


def _build_machines_for_lab(
    lab_id: str,
    prefix: str,
    count: int,
    out_of_service_indices: set[int] | None = None,
) -> list[Machine]:
    broken = out_of_service_indices or set()
    machines: list[Machine] = []
    for idx in range(1, count + 1):
        status = MachineStatus.OUT_OF_SERVICE if idx in broken else MachineStatus.IN_SERVICE
        machines.append(
            Machine(
                machine_id=f"M-{prefix}-{idx:02d}",
                lab_id=lab_id,
                code=f"{prefix}-PC{idx:02d}",
                status=status,
            )
        )
    return machines


def _build_mark_uncovered_uc(
    *,
    shift_repo: ShiftRepository,
    attendance_repo: AttendanceRepository,
    coordinator_repo: CoordinatorRepository,
    reservation_repo: ReservationRepository,
    lab_repo: LaboratoryRepository,
    assistant_repo: AssistantRepository,
    closure_repo: MonthlyClosureRepository,
    clock: ClockPort,
    notifications: NotificationPort | None,
    uow: UnitOfWork | None = None,
) -> MarkUncoveredShiftsUseCase:
    return MarkUncoveredShiftsUseCase(
        shift_repo=shift_repo,
        attendance_repo=attendance_repo,
        coordinator_repo=coordinator_repo,
        reservation_repo=reservation_repo,
        clock_port=clock,
        notification_port=notifications,
        lab_repo=lab_repo,
        assistant_repo=assistant_repo,
        closure_repo=closure_repo,
        uow=uow,
    )


def create_seeded_container(initial_time: datetime | None = None) -> AppContainer:
    """Build a freshly seeded AppContainer wired to real CompuLab use cases."""
    coordinator_repo = InMemoryCoordinatorRepository()
    lab_repo = InMemoryLaboratoryRepository()
    assistant_repo = InMemoryAssistantRepository()
    shift_repo = InMemoryShiftRepository()
    machine_repo = InMemoryMachineRepository()
    reservation_repo = InMemoryReservationRepository()
    attendance_repo = InMemoryAttendanceRepository()
    tariff_policy_repo = InMemoryTariffPolicyRepository()
    closure_repo = InMemoryMonthlyClosureRepository()

    clock = FakeClock(initial_time or DEFAULT_INITIAL_TIME)
    notifications = InMemoryNotificationAdapter()
    exporter = CsvBecasFileExporter()

    students = (
        StudentProfile("202401001", "Esteban Calderón", "ecalderon@estudiantec.cr", active=True),
        StudentProfile("202401002", "Lucía Quesada", "lquesada@estudiantec.cr", active=True),
        StudentProfile("202401003", "Mateo Solís", "msolis@estudiantec.cr", active=True),
        StudentProfile("202401004", "Daniela Monge", "dmonge@estudiantec.cr", active=True),
        StudentProfile("202401005", "Sebastián Araya", "saraya@estudiantec.cr", active=True),
        StudentProfile("202310142", "Diego Fernández", "dfernandez@estudiantec.cr", active=True),
        StudentProfile("202208915", "Mariana Castro", "mcastro@estudiantec.cr", active=True),
        StudentProfile("202405310", "Gabriel Mora", "gmora@estudiantec.cr", active=True),
        StudentProfile("202099999", "Nicolás Brenes (Inactivo)", "nbrenes@estudiantec.cr", active=False),
    )
    identity_directory = StaticIdentityDirectory(list(students))

    # 4 Laboratories across 2 campuses (3 in Cartago, 1 in San Carlos)
    labs = (
        Laboratory("LAB-C1", "Lab Rojo", "Campus Central Cartago (B3)", 24),
        Laboratory("LAB-C2", "Lab Azul", "Campus Central Cartago (B3)", 20),
        Laboratory("LAB-SJ2", "Tierra Media", "Campus Central Cartago (B3)", 32),
        Laboratory("LAB-SJ1", "Laboratorio Computación", "Campus Tecnológico Local San Carlos", 18),
    )
    for lab in labs:
        lab_repo.save(lab)

    # Coordinators (Support + 4 Lab Coordinators)
    coordinators = (
        Coordinator("C-SUP", "Sofía Vargas", CoordinatorRole.SUPPORT_COORDINATOR, None, email="svargas@tec.ac.cr"),
        Coordinator("C-C1", "Carlos Méndez", CoordinatorRole.LAB_COORDINATOR, "LAB-C1", email="cmendez@tec.ac.cr"),
        Coordinator("C-C2", "Laura Jiménez", CoordinatorRole.LAB_COORDINATOR, "LAB-C2", email="ljimenez@tec.ac.cr"),
        Coordinator("C-SJ1", "Andrés Solano", CoordinatorRole.LAB_COORDINATOR, "LAB-SJ1", email="asolano@tec.ac.cr"),
        Coordinator("C-SJ2", "Valeria Rojas", CoordinatorRole.LAB_COORDINATOR, "LAB-SJ2", email="vrojas@tec.ac.cr"),
    )
    for coord in coordinators:
        coordinator_repo.save(coord)

    # 4 Assistants (Cat A, Cat B, and 1 RESIGNED assistant)
    assistants = (
        Assistant(
            assistant_id="A-01",
            student_id="202310142",
            full_name="Diego Fernández",
            category=AssistantCategory.CATEGORY_A,
            weekly_hours_cap=Decimal("12"),
            status=AssistantStatus.ACTIVE,
            availability=(
                AvailabilityBlock("LAB-C1", 0, time(8, 0), time(18, 0)),
                AvailabilityBlock("LAB-C1", 2, time(8, 0), time(18, 0)),
                AvailabilityBlock("LAB-C1", 4, time(13, 0), time(21, 0)),
                AvailabilityBlock("LAB-C1", 6, time(8, 0), time(14, 0)),
                AvailabilityBlock("LAB-C2", 1, time(8, 0), time(16, 0)),
            ),
            email="dfernandez@tec.ac.cr",
        ),
        Assistant(
            assistant_id="A-02",
            student_id="202208915",
            full_name="Mariana Castro",
            category=AssistantCategory.CATEGORY_B,
            weekly_hours_cap=Decimal("16"),
            status=AssistantStatus.ACTIVE,
            availability=(
                AvailabilityBlock("LAB-C2", 0, time(13, 0), time(21, 0)),
                AvailabilityBlock("LAB-C2", 3, time(8, 0), time(17, 0)),
                AvailabilityBlock("LAB-C2", 5, time(8, 0), time(17, 0)),
                AvailabilityBlock("LAB-C2", 6, time(8, 0), time(18, 0)),
                AvailabilityBlock("LAB-C1", 2, time(11, 0), time(18, 0)),
                AvailabilityBlock("LAB-C1", 6, time(13, 0), time(21, 0)),
            ),
            email="mcastro@tec.ac.cr",
        ),
        Assistant(
            assistant_id="A-03",
            student_id="202405310",
            full_name="Gabriel Mora",
            category=AssistantCategory.CATEGORY_B,
            weekly_hours_cap=Decimal("12"),
            status=AssistantStatus.ACTIVE,
            availability=(
                AvailabilityBlock("LAB-SJ1", 0, time(8, 0), time(17, 0)),
                AvailabilityBlock("LAB-SJ1", 1, time(13, 0), time(21, 0)),
                AvailabilityBlock("LAB-SJ1", 6, time(8, 0), time(17, 0)),
                AvailabilityBlock("LAB-SJ2", 2, time(8, 0), time(17, 0)),
                AvailabilityBlock("LAB-SJ2", 5, time(9, 0), time(17, 0)),
                AvailabilityBlock("LAB-SJ2", 6, time(13, 0), time(21, 0)),
            ),
            email="gmora@tec.ac.cr",
        ),
        Assistant(
            assistant_id="A-INACTIVE",
            student_id="202104401",
            full_name="Camila Navarro",
            category=AssistantCategory.CATEGORY_A,
            weekly_hours_cap=Decimal("10"),
            status=AssistantStatus.RESIGNED,
            availability=(
                AvailabilityBlock("LAB-SJ1", 3, time(8, 0), time(17, 0)),
                AvailabilityBlock("LAB-C1", 1, time(8, 0), time(17, 0)),
            ),
            email="cnavarro@tec.ac.cr",
        ),
    )
    for assistant in assistants:
        assistant_repo.save(assistant)

    # Machines across the 4 labs (M-C1-04 is OUT_OF_SERVICE)
    all_machines = (
        _build_machines_for_lab("LAB-C1", "C1", 24, out_of_service_indices={4})
        + _build_machines_for_lab("LAB-C2", "C2", 20)
        + _build_machines_for_lab("LAB-SJ2", "SJ2", 32)
        + _build_machines_for_lab("LAB-SJ1", "SJ1", 18)
    )
    for machine in all_machines:
        machine_repo.save(machine)

    # Initial scheduled shifts (morning, afternoon, evening >= 18:00, and weekend)
    # Note: 2026-11-01 is Sunday (W44); LAB-SJ2 has no morning shift so it shows CLOSED at 08:30.
    initial_shifts = (
        Shift("SH-101", "LAB-C1", "A-01", TimeSlot(date(2026, 11, 1), time(8, 0), time(12, 0))),
        Shift("SH-102", "LAB-C1", "A-02", TimeSlot(date(2026, 11, 1), time(18, 0), time(21, 0))),
        Shift("SH-103", "LAB-C2", "A-02", TimeSlot(date(2026, 11, 1), time(8, 0), time(12, 0))),
        Shift("SH-104", "LAB-SJ1", "A-03", TimeSlot(date(2026, 11, 1), time(8, 0), time(12, 0))),
        Shift("SH-105", "LAB-SJ2", "A-03", TimeSlot(date(2026, 11, 1), time(13, 0), time(17, 0))),
        Shift("SH-106", "LAB-C1", "A-01", TimeSlot(date(2026, 11, 2), time(8, 0), time(12, 0))),
        Shift("SH-107", "LAB-C2", "A-02", TimeSlot(date(2026, 11, 2), time(18, 0), time(21, 0))),
        Shift("SH-108", "LAB-SJ1", "A-03", TimeSlot(date(2026, 11, 2), time(8, 0), time(12, 0))),
        Shift("SH-109", "LAB-C1", "A-01", TimeSlot(date(2026, 11, 4), time(8, 0), time(12, 0))),
        Shift("SH-110", "LAB-SJ2", "A-03", TimeSlot(date(2026, 11, 4), time(13, 0), time(17, 0))),
        Shift("SH-111", "LAB-C2", "A-02", TimeSlot(date(2026, 11, 7), time(9, 0), time(13, 0))),
    )
    known_shift_dates: set[date] = set()
    for shift in initial_shifts:
        shift_repo.save(shift)
        known_shift_dates.add(shift.slot.day_date)

    # Initial reservations on 2026-11-01
    # RES-101: 08:00-10:00 ACTIVE -> past 15-min grace at 08:30 (ready for no-show release!)
    # RES-102: 08:20-10:20 ACTIVE -> still inside grace window at 08:30; expires after +10 min clock advance
    # RES-103: 08:00-10:00 CHECKED_IN -> student actively using workstation
    # RES-104: 09:00-11:00 ACTIVE -> upcoming reservation
    initial_reservations = (
        Reservation(
            reservation_id="RES-101",
            lab_id="LAB-C1",
            machine_id="M-C1-01",
            student_id="202401005",
            slot=TimeSlot(date(2026, 11, 1), time(8, 0), time(10, 0)),
            status=ReservationStatus.ACTIVE,
            created_at=datetime(2026, 10, 31, 18, 0),
        ),
        Reservation(
            reservation_id="RES-102",
            lab_id="LAB-C2",
            machine_id="M-C2-02",
            student_id="202401002",
            slot=TimeSlot(date(2026, 11, 1), time(8, 20), time(10, 20)),
            status=ReservationStatus.ACTIVE,
            created_at=datetime(2026, 11, 1, 7, 45),
        ),
        Reservation(
            reservation_id="RES-103",
            lab_id="LAB-C2",
            machine_id="M-C2-05",
            student_id="202401003",
            slot=TimeSlot(date(2026, 11, 1), time(8, 0), time(10, 0)),
            status=ReservationStatus.CHECKED_IN,
            created_at=datetime(2026, 10, 31, 20, 15),
        ),
        Reservation(
            reservation_id="RES-104",
            lab_id="LAB-SJ1",
            machine_id="M-SJ1-01",
            student_id="202401004",
            slot=TimeSlot(date(2026, 11, 1), time(9, 0), time(11, 0)),
            status=ReservationStatus.ACTIVE,
            created_at=datetime(2026, 11, 1, 8, 5),
        ),
    )
    for res in initial_reservations:
        reservation_repo.save(res)

    # Closed attendance records for October 2026 (2026-10) ready to close month
    october_attendance = (
        # A-01 (Cap 12h/week): Week 41 = 11h, Week 42 = 14h (2h unpaid excess!), Week 43 = 8h
        AttendanceRecord(
            "ATT-1001", "SH-OCT-01", "A-01", "LAB-C1", datetime(2026, 10, 5, 8, 0), datetime(2026, 10, 5, 12, 0)
        ),
        AttendanceRecord(
            "ATT-1002", "SH-OCT-02", "A-01", "LAB-C1", datetime(2026, 10, 7, 8, 0), datetime(2026, 10, 7, 12, 0)
        ),
        AttendanceRecord(
            "ATT-1003", "SH-OCT-03", "A-01", "LAB-C1", datetime(2026, 10, 9, 18, 0), datetime(2026, 10, 9, 21, 0)
        ),
        AttendanceRecord(
            "ATT-1004", "SH-OCT-04", "A-01", "LAB-C1", datetime(2026, 10, 12, 8, 0), datetime(2026, 10, 12, 13, 0)
        ),
        AttendanceRecord(
            "ATT-1005", "SH-OCT-05", "A-01", "LAB-C1", datetime(2026, 10, 14, 8, 0), datetime(2026, 10, 14, 13, 0)
        ),
        AttendanceRecord(
            "ATT-1006", "SH-OCT-06", "A-01", "LAB-C1", datetime(2026, 10, 16, 13, 0), datetime(2026, 10, 16, 17, 0)
        ),
        AttendanceRecord(
            "ATT-1007", "SH-OCT-07", "A-01", "LAB-C1", datetime(2026, 10, 19, 8, 0), datetime(2026, 10, 19, 12, 0)
        ),
        AttendanceRecord(
            "ATT-1008", "SH-OCT-08", "A-01", "LAB-C1", datetime(2026, 10, 25, 9, 0), datetime(2026, 10, 25, 13, 0)
        ),
        # A-02 (Cap 16h/week): 12h regular + 12h surcharge
        AttendanceRecord(
            "ATT-1009", "SH-OCT-09", "A-02", "LAB-C2", datetime(2026, 10, 6, 13, 0), datetime(2026, 10, 6, 17, 0)
        ),
        AttendanceRecord(
            "ATT-1010", "SH-OCT-10", "A-02", "LAB-C2", datetime(2026, 10, 10, 9, 0), datetime(2026, 10, 10, 13, 0)
        ),
        AttendanceRecord(
            "ATT-1011", "SH-OCT-11", "A-02", "LAB-C2", datetime(2026, 10, 13, 18, 0), datetime(2026, 10, 13, 22, 0)
        ),
        AttendanceRecord(
            "ATT-1012", "SH-OCT-12", "A-02", "LAB-C2", datetime(2026, 10, 15, 8, 0), datetime(2026, 10, 15, 12, 0)
        ),
        AttendanceRecord(
            "ATT-1013", "SH-OCT-13", "A-02", "LAB-C2", datetime(2026, 10, 20, 13, 0), datetime(2026, 10, 20, 17, 0)
        ),
        AttendanceRecord(
            "ATT-1014", "SH-OCT-14", "A-02", "LAB-C2", datetime(2026, 10, 24, 9, 0), datetime(2026, 10, 24, 13, 0)
        ),
        # A-03 (Cap 12h/week): 8h regular + 6h surcharge
        AttendanceRecord(
            "ATT-1015", "SH-OCT-15", "A-03", "LAB-SJ1", datetime(2026, 10, 12, 8, 0), datetime(2026, 10, 12, 12, 0)
        ),
        AttendanceRecord(
            "ATT-1016", "SH-OCT-16", "A-03", "LAB-SJ1", datetime(2026, 10, 15, 18, 0), datetime(2026, 10, 15, 21, 0)
        ),
        AttendanceRecord(
            "ATT-1017", "SH-OCT-17", "A-03", "LAB-SJ2", datetime(2026, 10, 19, 8, 0), datetime(2026, 10, 19, 12, 0)
        ),
        AttendanceRecord(
            "ATT-1018", "SH-OCT-18", "A-03", "LAB-SJ2", datetime(2026, 10, 22, 18, 0), datetime(2026, 10, 22, 21, 0)
        ),
    )
    # Scheduled shifts behind the October attendance. Payroll applies the surcharge by
    # the scheduled shift start (18:00 or later, or Saturday/Sunday): SH-OCT-03/11/16/18
    # start at 18:00 and SH-OCT-08/10/14 fall on a weekend. They already took place,
    # so they are COMPLETED; times match the attendance marks exactly.
    for record in october_attendance:
        assert record.check_out is not None
        shift_repo.save(
            Shift(
                shift_id=record.shift_id,
                lab_id=record.lab_id,
                assistant_id=record.assistant_id,
                slot=TimeSlot(record.check_in.date(), record.check_in.time(), record.check_out.time()),
                status=ShiftStatus.COMPLETED,
            )
        )
    for record in october_attendance:
        attendance_repo.save(record)

    # Tariff Policy TP-2026-S2
    tariff_policy = TariffPolicy(
        policy_id="TP-2026-S2",
        effective_from=date(2026, 7, 1),
        rate_cat_a=Money("2200", "CRC"),
        rate_cat_b=Money("2750", "CRC"),
        surcharge_percent=Decimal("25"),
    )
    tariff_policy_repo.save(tariff_policy)

    assign_shift_uc = AssignShiftUseCase(
        coordinator_repo=coordinator_repo,
        lab_repo=lab_repo,
        assistant_repo=assistant_repo,
        shift_repo=shift_repo,
        clock_port=clock,
        notification_port=notifications,
    )
    change_machine_status_uc = ChangeMachineStatusUseCase(
        machine_repo=machine_repo,
        reservation_repo=reservation_repo,
        shift_repo=shift_repo,
        attendance_repo=attendance_repo,
        assistant_repo=assistant_repo,
        coordinator_repo=coordinator_repo,
        clock_port=clock,
        notification_port=notifications,
        lab_repo=lab_repo,
    )
    record_attendance_uc = RecordAttendanceUseCase(
        assistant_repo=assistant_repo,
        shift_repo=shift_repo,
        attendance_repo=attendance_repo,
        clock_port=clock,
        closure_repo=closure_repo,
        coordinator_repo=coordinator_repo,
        notification_port=notifications,
    )
    reserve_machine_uc = ReserveMachineUseCase(
        lab_repo=lab_repo,
        machine_repo=machine_repo,
        shift_repo=shift_repo,
        reservation_repo=reservation_repo,
        clock_port=clock,
        identity_directory=identity_directory,
        notification_port=notifications,
    )
    manage_reservation_uc = ManageReservationUseCase(
        reservation_repo=reservation_repo,
        shift_repo=shift_repo,
        attendance_repo=attendance_repo,
        assistant_repo=assistant_repo,
        coordinator_repo=coordinator_repo,
        clock_port=clock,
    )
    release_noshows_uc = ReleaseNoShowReservationsUseCase(
        reservation_repo=reservation_repo,
        clock_port=clock,
        notification_port=notifications,
        shift_repo=shift_repo,
        attendance_repo=attendance_repo,
        lab_repo=lab_repo,
        coordinator_repo=coordinator_repo,
    )
    close_month_uc = CloseMonthUseCase(
        coordinator_repo=coordinator_repo,
        assistant_repo=assistant_repo,
        attendance_repo=attendance_repo,
        tariff_policy_repo=tariff_policy_repo,
        closure_repo=closure_repo,
        exporter_port=exporter,
        notification_port=notifications,
        clock_port=clock,
        shift_repo=shift_repo,
    )
    mark_uncovered_uc = _build_mark_uncovered_uc(
        shift_repo=shift_repo,
        attendance_repo=attendance_repo,
        coordinator_repo=coordinator_repo,
        reservation_repo=reservation_repo,
        lab_repo=lab_repo,
        assistant_repo=assistant_repo,
        closure_repo=closure_repo,
        clock=clock,
        notifications=notifications,
    )

    return AppContainer(
        coordinator_repo=coordinator_repo,
        lab_repo=lab_repo,
        assistant_repo=assistant_repo,
        shift_repo=shift_repo,
        machine_repo=machine_repo,
        reservation_repo=reservation_repo,
        attendance_repo=attendance_repo,
        tariff_policy_repo=tariff_policy_repo,
        closure_repo=closure_repo,
        clock=clock,
        notifications=notifications,
        exporter=exporter,
        identity_directory=identity_directory,
        assign_shift_uc=assign_shift_uc,
        reserve_machine_uc=reserve_machine_uc,
        manage_reservation_uc=manage_reservation_uc,
        release_noshows_uc=release_noshows_uc,
        close_month_uc=close_month_uc,
        mark_uncovered_uc=mark_uncovered_uc,
        change_machine_status_uc=change_machine_status_uc,
        record_attendance_uc=record_attendance_uc,
        students=students,
        known_shift_dates=known_shift_dates,
        known_attendance_months={(2026, 10)},
    )


@dataclass(frozen=True)
class _CoveragePersona:
    assistant_id: str
    student_id: str
    full_name: str
    email: str
    category: AssistantCategory


# Regular assistants that cover each lab's opening hours when the system runs on the
# real clock. They are separate people from the demo students and assistants.
COVERAGE_WEEKLY_CAP = Decimal("20")
COVERAGE_PERSONAS: dict[str, tuple[_CoveragePersona, ...]] = {
    "LAB-C1": (
        _CoveragePersona(
            "A-C1-01", "202230101", "Valentina Ramírez Solano", "vramirez@tec.ac.cr", AssistantCategory.CATEGORY_A
        ),
        _CoveragePersona(
            "A-C1-02", "202230102", "José Pablo Chaves Ureña", "jchaves@tec.ac.cr", AssistantCategory.CATEGORY_B
        ),
        _CoveragePersona(
            "A-C1-03", "202230103", "Andrea Porras Jiménez", "aporras@tec.ac.cr", AssistantCategory.CATEGORY_A
        ),
        _CoveragePersona(
            "A-C1-04", "202230104", "Kevin Alvarado Mora", "kalvarado@tec.ac.cr", AssistantCategory.CATEGORY_B
        ),
        _CoveragePersona(
            "A-C1-05", "202230105", "Natalia Quirós Vega", "nquiros@tec.ac.cr", AssistantCategory.CATEGORY_A
        ),
    ),
    "LAB-C2": (
        _CoveragePersona(
            "A-C2-01", "202230201", "Fabián Arias Rojas", "farias@tec.ac.cr", AssistantCategory.CATEGORY_B
        ),
        _CoveragePersona(
            "A-C2-02", "202230202", "Sofía Montero Brenes", "smontero@tec.ac.cr", AssistantCategory.CATEGORY_A
        ),
        _CoveragePersona(
            "A-C2-03", "202230203", "Daniel Herrera Cordero", "dherrera@tec.ac.cr", AssistantCategory.CATEGORY_A
        ),
        _CoveragePersona(
            "A-C2-04", "202230204", "María José Salas Campos", "msalas@tec.ac.cr", AssistantCategory.CATEGORY_B
        ),
        _CoveragePersona(
            "A-C2-05", "202230205", "Alejandro Vargas Picado", "avargas@tec.ac.cr", AssistantCategory.CATEGORY_A
        ),
    ),
    "LAB-SJ1": (
        _CoveragePersona(
            "A-SJ1-01", "202230301", "Camila Esquivel Rodríguez", "cesquivel@tec.ac.cr", AssistantCategory.CATEGORY_B
        ),
        _CoveragePersona(
            "A-SJ1-02", "202230302", "Luis Diego Barrantes Soto", "lbarrantes@tec.ac.cr", AssistantCategory.CATEGORY_A
        ),
        _CoveragePersona(
            "A-SJ1-03", "202230303", "Paula Méndez Zúñiga", "pmendez@tec.ac.cr", AssistantCategory.CATEGORY_B
        ),
        _CoveragePersona(
            "A-SJ1-04", "202230304", "Gabriela Segura Navarro", "gsegura@tec.ac.cr", AssistantCategory.CATEGORY_A
        ),
        _CoveragePersona(
            "A-SJ1-05", "202230305", "Andrés Villalobos Castro", "avillalobos@tec.ac.cr", AssistantCategory.CATEGORY_B
        ),
    ),
    "LAB-SJ2": (
        _CoveragePersona(
            "A-SJ2-01", "202230401", "Mariela Cascante León", "mcascante@tec.ac.cr", AssistantCategory.CATEGORY_A
        ),
        _CoveragePersona(
            "A-SJ2-02", "202230402", "Esteban Arguedas Solís", "earguedas@tec.ac.cr", AssistantCategory.CATEGORY_B
        ),
        _CoveragePersona(
            "A-SJ2-03", "202230403", "Ricardo Umaña Fallas", "rumana@tec.ac.cr", AssistantCategory.CATEGORY_A
        ),
        _CoveragePersona(
            "A-SJ2-04", "202230404", "Daniela Pacheco Ríos", "dpacheco@tec.ac.cr", AssistantCategory.CATEGORY_B
        ),
        _CoveragePersona(
            "A-SJ2-05", "202230405", "Jorge Cordero Alfaro", "jcordero@tec.ac.cr", AssistantCategory.CATEGORY_A
        ),
    ),
}

# Opening hours, split into shift blocks: Monday-Friday 07:00-21:00, Saturday
# and Sunday closed. 70 h per lab and week; five assistants with a 20 h
# cap (100 h) can always cover it.
COVERAGE_BLOCKS: dict[int, tuple[tuple[time, time], ...]] = {
    weekday: (
        (time(7, 0), time(11, 0)),
        (time(11, 0), time(15, 0)),
        (time(15, 0), time(18, 0)),
        (time(18, 0), time(21, 0)),
    )
    for weekday in range(5)
}


def _coverage_assistant(lab_id: str, persona: _CoveragePersona) -> Assistant:
    availability = tuple(
        AvailabilityBlock(lab_id, weekday, blocks[0][0], blocks[-1][1])
        for weekday, blocks in sorted(COVERAGE_BLOCKS.items())
    )
    return Assistant(
        assistant_id=persona.assistant_id,
        student_id=persona.student_id,
        full_name=persona.full_name,
        category=persona.category,
        weekly_hours_cap=COVERAGE_WEEKLY_CAP,
        status=AssistantStatus.ACTIVE,
        availability=availability,
        email=persona.email,
    )


def ensure_real_schedules(
    container: AppContainer,
    start_date: date,
    days: int = 45,
) -> None:
    """Schedule regular shifts so every lab is staffed during its opening hours.

    Used with the real clock. Each uncovered part of a block (e.g. Monday
    07:00-11:00) goes to the lab's coverage assistant with the fewest hours that
    week, through the same domain rules as a coordinator assignment (no overlaps,
    weekly cap, declared availability). Existing shifts are kept whatever their
    status, blocks that already ended are not scheduled after the fact, and a block
    nobody can take stays unstaffed. Idempotent.
    """
    support = next(iter(container.coordinator_repo.list_by_role(CoordinatorRole.SUPPORT_COORDINATOR)), None)
    if support is None:
        return
    service = ShiftAssignmentDomainService()

    coverage_ids = {p.assistant_id for personas in COVERAGE_PERSONAS.values() for p in personas}
    all_assistants = container.assistant_repo.list_all()
    pools: dict[str, tuple[Laboratory, list[Assistant]]] = {}
    created_coverage_ids: list[str] = []
    for lab_id, personas in COVERAGE_PERSONAS.items():
        lab = container.lab_repo.get_by_id(lab_id)
        if lab is None:
            continue
        pool: list[Assistant] = [
            a
            for a in all_assistants
            if a.assistant_id not in coverage_ids
            and a.status == AssistantStatus.ACTIVE
            and any(b.lab_id == lab_id for b in a.availability)
        ]
        for persona in personas:
            assistant = container.assistant_repo.get_by_id(persona.assistant_id)
            if assistant is None:
                assistant = _coverage_assistant(lab_id, persona)
                container.assistant_repo.save(assistant)
                created_coverage_ids.append(persona.assistant_id)
            pool.append(assistant)
        pools[lab_id] = (lab, pool)

    if created_coverage_ids and container.db is not None:
        try:
            from compulab.web.auth import get_default_password_hashes

            default_hash = get_default_password_hashes().get("assistant")
            if default_hash:
                container.db.save_credentials({aid: ("assistant", default_hash) for aid in created_coverage_ids})
        except Exception:
            pass

    rng = random.Random()
    now = container.clock.now()
    week_cache: dict[tuple[str, int, int], list[Shift]] = {}

    def week_shifts(assistant_id: str, iso_year: int, iso_week: int) -> list[Shift]:
        key = (assistant_id, iso_year, iso_week)
        if key not in week_cache:
            week_cache[key] = container.shift_repo.list_by_assistant_and_week(assistant_id, iso_year, iso_week)
        return week_cache[key]

    def week_hours(assistant_id: str, iso_year: int, iso_week: int) -> Decimal:
        return sum(
            (
                s.duration_hours()
                for s in week_shifts(assistant_id, iso_year, iso_week)
                if s.status in (ShiftStatus.SCHEDULED, ShiftStatus.COMPLETED)
            ),
            Decimal("0"),
        )

    added_any = False
    for offset in range(days):
        day = start_date + timedelta(days=offset)
        blocks = COVERAGE_BLOCKS.get(day.weekday(), ())
        iso_year, iso_week = day.isocalendar()[:2]
        for lab, pool in pools.values():
            lab_shifts = container.shift_repo.list_by_lab_and_date(lab.lab_id, day)
            for block_start, block_end in blocks:
                # Any existing shift (also an UNCOVERED or COMPLETED one) keeps its block:
                # history is never rewritten, and a block that already ended is not
                # scheduled after the fact (it would only turn UNCOVERED at once).
                busy = [(s.slot.start_time, s.slot.end_time) for s in lab_shifts]
                for start, end in _free_intervals(block_start, block_end, busy):
                    slot = TimeSlot(day, start, end)
                    if slot.end_datetime() <= now:
                        continue
                    candidates = [a for a in pool if a.status == AssistantStatus.ACTIVE]
                    rng.shuffle(candidates)
                    candidates.sort(
                        key=lambda a: (
                            1 if a.assistant_id in coverage_ids else 0,
                            week_hours(a.assistant_id, iso_year, iso_week),
                        ),
                    )
                    for assistant in candidates:
                        try:
                            shift = service.assign_shift(
                                coordinator=support,
                                lab=lab,
                                assistant=assistant,
                                slot=slot,
                                lab_shifts_on_day=lab_shifts,
                                assistant_shifts_in_week=week_shifts(assistant.assistant_id, iso_year, iso_week),
                                shift_id=f"SH-{lab.lab_id}-{day.strftime('%Y%m%d')}-{start.strftime('%H%M')}",
                            )
                        except DomainError:
                            continue
                        container.shift_repo.save(shift)
                        lab_shifts.append(shift)
                        week_shifts(assistant.assistant_id, iso_year, iso_week).append(shift)
                        added_any = True
                        break
        if blocks:
            container.known_shift_dates.add(day)

    if added_any and container.db is not None:
        container.db.set_meta(
            "known_shift_dates",
            sorted(d.isoformat() for d in container.known_shift_dates),
        )


def _free_intervals(start: time, end: time, busy: list[tuple[time, time]]) -> list[tuple[time, time]]:
    """Return the parts of [start, end) not covered by any busy interval."""
    free: list[tuple[time, time]] = []
    cursor = start
    for busy_start, busy_end in sorted(busy):
        if busy_end <= cursor or busy_start >= end:
            continue
        if busy_start > cursor:
            free.append((cursor, busy_start))
        cursor = max(cursor, busy_end)
        if cursor >= end:
            return free
    if cursor < end:
        free.append((cursor, end))
    return free


def settle_expired_reservations(container: AppContainer) -> int:
    """Apply the time-based rules for the current clock.

    * RN 4.1: an ACTIVE reservation without check-in 15 minutes after its start is
      released automatically (ReleaseNoShowReservationsUseCase), and the student is
      notified.
    * Statement 3.5: a SCHEDULED shift that ended with no check-in becomes UNCOVERED;
      the lab and support coordinators are notified, and the still ACTIVE
      reservations of that lab that are left without coverage are cancelled and
      their students notified (MarkUncoveredShiftsUseCase).
    * A CHECKED_IN reservation whose slot has ended is COMPLETED.

    Runs on every state read and before mutating reservations or attendance.
    Returns the number of reservations changed.
    """
    settled = container.release_noshows_uc.execute().released_count
    settled += len(container.mark_uncovered_uc.execute().cancelled_reservation_ids)
    now = container.clock.now()
    for res in container.reservation_repo.list_all():
        if res.status == ReservationStatus.CHECKED_IN and res.slot.end_datetime() <= now:
            res.complete()
            container.reservation_repo.save(res)
            settled += 1
    return settled


def create_sqlite_container(
    db_path: Path | str | None = None,
    initial_time: datetime | None = None,
    reset: bool = False,
    use_real_clock: bool = False,
    seed: bool = True,
    demo_staff: bool = False,
) -> AppContainer:
    """Build an AppContainer backed by SQLite repositories, seeding if empty or reset."""
    resolved_path = db_path if db_path is not None else DEFAULT_DB_PATH
    return create_persistent_container(
        open_sqlite_store(resolved_path),
        initial_time=initial_time,
        reset=reset,
        use_real_clock=use_real_clock,
        seed=seed,
        demo_staff=demo_staff,
    )


def _all_coordinators(coordinator_repo: Any) -> list[Coordinator]:
    return coordinator_repo.list_by_role(CoordinatorRole.SUPPORT_COORDINATOR) + coordinator_repo.list_by_role(
        CoordinatorRole.LAB_COORDINATOR
    )


def _settle_seed_history(seeded: AppContainer, until: datetime) -> None:
    """Apply the time rules once, silently, to demo data that is already in the past.

    With the real clock the fixed demo data set (November 2026) can lie in the
    past: its reservations and shifts are settled as history (no-shows released,
    shifts nobody checked in marked UNCOVERED, used reservations completed)
    without notifying anyone about events that never happened live.
    """
    clock = FakeClock(until)
    ReleaseNoShowReservationsUseCase(seeded.reservation_repo, clock, None).execute()
    _build_mark_uncovered_uc(
        shift_repo=seeded.shift_repo,
        attendance_repo=seeded.attendance_repo,
        coordinator_repo=seeded.coordinator_repo,
        reservation_repo=seeded.reservation_repo,
        lab_repo=seeded.lab_repo,
        assistant_repo=seeded.assistant_repo,
        closure_repo=seeded.closure_repo,
        clock=clock,
        notifications=None,
    ).execute()
    for res in seeded.reservation_repo.list_all():
        if res.status == ReservationStatus.CHECKED_IN and res.slot.end_datetime() <= until:
            res.complete()
            seeded.reservation_repo.save(res)


def _seed_store(
    store: PersistenceStore,
    initial_time: datetime | None,
    history_until: datetime | None = None,
) -> None:
    """Copy the deterministic demo data set into an empty persistent store.

    ``history_until`` (real clock only) settles the part of the demo data that is
    already in the past before it is stored; see :func:`_settle_seed_history`.
    """
    from compulab.web.auth import get_default_password_hashes

    db = store.db
    seeded = create_seeded_container(initial_time)
    if history_until is not None:
        _settle_seed_history(seeded, history_until)

    # Parents before children, so the PostgreSQL foreign keys always hold.
    labs = seeded.lab_repo.list_all()
    for lab in labs:
        store.lab_repo.save(lab)
    for coord in _all_coordinators(seeded.coordinator_repo):
        store.coordinator_repo.save(coord)
    for assistant in seeded.assistant_repo.list_all():
        store.assistant_repo.save(assistant)
    for lab in labs:
        for machine in seeded.machine_repo.list_by_lab(lab.lab_id):
            store.machine_repo.save(machine)
        for d in sorted(seeded.known_shift_dates):
            for shift in seeded.shift_repo.list_by_lab_and_date(lab.lab_id, d):
                store.shift_repo.save(shift)
    attendance = [
        record
        for year, month in sorted(seeded.known_attendance_months)
        for record in seeded.attendance_repo.list_by_month(year, month)
    ]
    # Past shifts referenced by the seeded attendance (e.g. SH-OCT-*).
    for record in attendance:
        shift = seeded.shift_repo.get_by_id(record.shift_id)
        if shift is not None:
            store.shift_repo.save(shift)
    for reservation in seeded.reservation_repo.list_all():
        store.reservation_repo.save(reservation)
    for record in attendance:
        store.attendance_repo.save(record)
    policy = seeded.tariff_policy_repo.get_effective_for(date(2026, 11, 1))
    if policy is not None:
        store.tariff_policy_repo.save(policy)

    db.save_students(seeded.students)
    db.save_credentials(get_default_password_hashes())
    db.set_meta(
        "known_shift_dates",
        sorted(d.isoformat() for d in seeded.known_shift_dates),
    )
    db.set_meta(
        "known_attendance_months",
        [list(pair) for pair in sorted(seeded.known_attendance_months)],
    )
    db.set_meta("closed_months", [])
    db.set_meta(
        "clock_iso",
        (initial_time or DEFAULT_INITIAL_TIME).isoformat(timespec="seconds"),
    )


def _backfill_seed_emails(store: PersistenceStore, initial_time: datetime | None) -> None:
    """Add institutional e-mails to coordinators/assistants of databases seeded before they existed."""
    coordinator_repo = store.coordinator_repo
    assistant_repo = store.assistant_repo
    seeded_emails_needed = any(not c.email for c in _all_coordinators(coordinator_repo)) or any(
        not a.email for a in assistant_repo.list_all()
    )
    if not seeded_emails_needed:
        return
    seeded = create_seeded_container(initial_time)
    seeded_coord_emails = {c.coordinator_id: c.email for c in _all_coordinators(seeded.coordinator_repo)}
    for existing_coord in _all_coordinators(coordinator_repo):
        if not existing_coord.email and existing_coord.coordinator_id in seeded_coord_emails:
            coordinator_repo.save(
                Coordinator(
                    coordinator_id=existing_coord.coordinator_id,
                    full_name=existing_coord.full_name,
                    role=existing_coord.role,
                    assigned_lab_id=existing_coord.assigned_lab_id,
                    email=seeded_coord_emails[existing_coord.coordinator_id],
                )
            )
    seeded_asst_emails = {a.assistant_id: a.email for a in seeded.assistant_repo.list_all()}
    seeded_asst_emails.update({p.assistant_id: p.email for personas in COVERAGE_PERSONAS.values() for p in personas})
    for existing_asst in assistant_repo.list_all():
        if not existing_asst.email and existing_asst.assistant_id in seeded_asst_emails:
            assistant_repo.save(
                Assistant(
                    assistant_id=existing_asst.assistant_id,
                    student_id=existing_asst.student_id,
                    full_name=existing_asst.full_name,
                    category=existing_asst.category,
                    weekly_hours_cap=existing_asst.weekly_hours_cap,
                    status=existing_asst.status,
                    availability=existing_asst.availability,
                    email=seeded_asst_emails[existing_asst.assistant_id],
                )
            )


SHARED_META_KEYS = ("known_shift_dates", "known_attendance_months", "closed_months")


def refresh_shared_state(container: AppContainer) -> None:
    """Re-read the process caches that other workers/replicas may have changed.

    Only meaningful for a shared database (PostgreSQL). Known dates/months only
    grow, so they are merged; closed months are authoritative in the database.
    """
    db = container.db
    if db is None:
        return
    meta = db.get_meta_many(list(SHARED_META_KEYS))
    if "known_shift_dates" in meta:
        container.known_shift_dates |= {date.fromisoformat(s) for s in meta["known_shift_dates"]}
    if "known_attendance_months" in meta:
        container.known_attendance_months |= {(int(pair[0]), int(pair[1])) for pair in meta["known_attendance_months"]}
    if "closed_months" in meta:
        container.closed_months = [(int(pair[0]), int(pair[1])) for pair in meta["closed_months"]]


def create_persistent_container(
    store: PersistenceStore,
    initial_time: datetime | None = None,
    reset: bool = False,
    use_real_clock: bool = False,
    seed: bool = True,
    demo_staff: bool = False,
) -> AppContainer:
    """Build an AppContainer on any persistent store (SQLite or PostgreSQL).

    The demo data set is loaded when the database is empty (and ``seed`` is
    true) or after ``reset``. Initialization runs under the store's init lock,
    so several workers starting at once never seed twice.
    """
    db = store.db
    with db.init_lock():
        if reset:
            db.clear_all()
        if not db.is_seeded():
            if seed or reset:
                _seed_store(
                    store,
                    initial_time,
                    history_until=SystemClock().now() if use_real_clock else None,
                )
            else:
                logger.warning("Database is empty and seeding is disabled (COMPULAB_SEED=false).")
        else:
            _backfill_seed_emails(store, initial_time)

    coordinator_repo = store.coordinator_repo
    lab_repo = store.lab_repo
    assistant_repo = store.assistant_repo
    shift_repo = store.shift_repo
    machine_repo = store.machine_repo
    reservation_repo = store.reservation_repo
    attendance_repo = store.attendance_repo
    tariff_policy_repo = store.tariff_policy_repo
    closure_repo = store.closure_repo

    students = db.load_students()
    known_shift_dates = {date.fromisoformat(s) for s in db.get_meta("known_shift_dates", [])}
    known_attendance_months = {
        (int(pair[0]), int(pair[1])) for pair in db.get_meta("known_attendance_months", [[2026, 10]])
    }
    closed_months = [(int(pair[0]), int(pair[1])) for pair in db.get_meta("closed_months", [])]

    clock: ClockPort = SystemClock() if use_real_clock else store.make_clock(initial_time or DEFAULT_INITIAL_TIME)
    notifications: NotificationPort = (
        store.notifications if store.notifications is not None else InMemoryNotificationAdapter()
    )
    exporter = CsvBecasFileExporter()
    identity_directory = StaticIdentityDirectory(list(students))
    uow: UnitOfWork | None = db if callable(getattr(db, "transaction", None)) else None

    assign_shift_uc = AssignShiftUseCase(
        coordinator_repo=coordinator_repo,
        lab_repo=lab_repo,
        assistant_repo=assistant_repo,
        shift_repo=shift_repo,
        clock_port=clock,
        notification_port=notifications,
    )
    change_machine_status_uc = ChangeMachineStatusUseCase(
        machine_repo=machine_repo,
        reservation_repo=reservation_repo,
        shift_repo=shift_repo,
        attendance_repo=attendance_repo,
        assistant_repo=assistant_repo,
        coordinator_repo=coordinator_repo,
        clock_port=clock,
        notification_port=notifications,
        lab_repo=lab_repo,
        uow=uow,
    )
    record_attendance_uc = RecordAttendanceUseCase(
        assistant_repo=assistant_repo,
        shift_repo=shift_repo,
        attendance_repo=attendance_repo,
        clock_port=clock,
        closure_repo=closure_repo,
        coordinator_repo=coordinator_repo,
        notification_port=notifications,
    )
    reserve_machine_uc = ReserveMachineUseCase(
        lab_repo=lab_repo,
        machine_repo=machine_repo,
        shift_repo=shift_repo,
        reservation_repo=reservation_repo,
        clock_port=clock,
        identity_directory=identity_directory,
        notification_port=notifications,
    )
    manage_reservation_uc = ManageReservationUseCase(
        reservation_repo=reservation_repo,
        shift_repo=shift_repo,
        attendance_repo=attendance_repo,
        assistant_repo=assistant_repo,
        coordinator_repo=coordinator_repo,
        clock_port=clock,
        uow=uow,
    )
    release_noshows_uc = ReleaseNoShowReservationsUseCase(
        reservation_repo=reservation_repo,
        clock_port=clock,
        notification_port=notifications,
        shift_repo=shift_repo,
        attendance_repo=attendance_repo,
        lab_repo=lab_repo,
        coordinator_repo=coordinator_repo,
    )
    close_month_uc = CloseMonthUseCase(
        coordinator_repo=coordinator_repo,
        assistant_repo=assistant_repo,
        attendance_repo=attendance_repo,
        tariff_policy_repo=tariff_policy_repo,
        closure_repo=closure_repo,
        exporter_port=exporter,
        notification_port=notifications,
        clock_port=clock,
        shift_repo=shift_repo,
        uow=uow,
    )
    mark_uncovered_uc = _build_mark_uncovered_uc(
        shift_repo=shift_repo,
        attendance_repo=attendance_repo,
        coordinator_repo=coordinator_repo,
        reservation_repo=reservation_repo,
        lab_repo=lab_repo,
        assistant_repo=assistant_repo,
        closure_repo=closure_repo,
        clock=clock,
        notifications=notifications,
        uow=uow,
    )

    container = AppContainer(
        coordinator_repo=coordinator_repo,
        lab_repo=lab_repo,
        assistant_repo=assistant_repo,
        shift_repo=shift_repo,
        machine_repo=machine_repo,
        reservation_repo=reservation_repo,
        attendance_repo=attendance_repo,
        tariff_policy_repo=tariff_policy_repo,
        closure_repo=closure_repo,
        clock=clock,
        notifications=notifications,
        exporter=exporter,
        identity_directory=identity_directory,
        assign_shift_uc=assign_shift_uc,
        reserve_machine_uc=reserve_machine_uc,
        manage_reservation_uc=manage_reservation_uc,
        release_noshows_uc=release_noshows_uc,
        close_month_uc=close_month_uc,
        mark_uncovered_uc=mark_uncovered_uc,
        change_machine_status_uc=change_machine_status_uc,
        record_attendance_uc=record_attendance_uc,
        students=students,
        known_shift_dates=known_shift_dates,
        known_attendance_months=known_attendance_months,
        closed_months=closed_months,
        db=db,
    )
    with db.init_lock():
        if use_real_clock and seed and demo_staff and db.is_seeded():
            ensure_real_schedules(container, clock.now().date(), days=45)
        settle_expired_reservations(container)
    return container
