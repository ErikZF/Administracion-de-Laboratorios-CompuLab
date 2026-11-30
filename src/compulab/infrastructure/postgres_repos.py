"""PostgreSQL 14 repository implementations for CompuLab (psycopg 3).

Mirrors ``sqlite_repos`` method by method (same ordering, same precision: times
are persisted at minute precision and timestamps at second precision, exactly
like the SQLite adapter) so both adapters are interchangeable behind the ports
of ``compulab.domain.ports``.

The schema lives in ``db/migrations`` and is applied by
``compulab.infrastructure.migrations``; this module never creates tables.

Concurrency model: one connection per process, guarded by a re-entrant lock
(the web runtime already serializes requests per process). Integrity is
enforced by the engine as a second line of defense (exclusion constraints,
partial unique indexes, closed-month triggers); the resulting errors are
translated to domain exceptions so the API answers 409 instead of 500.

``psycopg`` is imported lazily, so SQLite-only installs never need it.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta
from decimal import Decimal
import logging
import threading
from typing import Any, TypeVar

from compulab.domain.entities import (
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
from compulab.domain.exceptions import (
    DomainError,
    InvariantViolationError,
    MonthClosureError,
    OverlapError,
    ReservationLimitError,
    StateConflictError,
)
from compulab.domain.ports import StudentProfile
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
from compulab.infrastructure.notifications import SentNotification

logger = logging.getLogger("compulab.postgres")

T = TypeVar("T")

# pg_advisory_lock key used to serialize seeding between workers/replicas.
INIT_LOCK_KEY = 74_201_002

# Every application table, for the demo reset (TRUNCATE skips row triggers).
APP_TABLES = (
    "notifications",
    "payroll_lines",
    "monthly_closures",
    "attendance_records",
    "reservations",
    "shifts",
    "assistant_availability",
    "assistants",
    "machines",
    "coordinators",
    "laboratories",
    "tariff_policies",
    "students",
    "auth_credentials",
    "app_meta",
)

CLOSED_MONTH_SQLSTATE = "SG001"

_OVERLAP_CONSTRAINTS = {
    "ex_shifts_assistant_no_overlap": "The assistant already has an overlapping scheduled shift.",
    "ex_reservations_machine_no_overlap": "The machine is already reserved during that time slot.",
}
_UNIQUE_MESSAGES: dict[str, tuple[type[DomainError], str]] = {
    "uq_reservations_one_occupying_per_student": (
        ReservationLimitError,
        "The student already has an active or checked-in reservation.",
    ),
    "monthly_closures_pkey": (MonthClosureError, "That month has already been closed."),
    "shifts_pkey": (StateConflictError, "A shift with that ID already exists."),
    "reservations_pkey": (StateConflictError, "A reservation with that ID already exists."),
    "attendance_records_pkey": (
        StateConflictError,
        "An attendance record with that ID already exists.",
    ),
    "uq_attendance_open_per_assistant": (
        InvariantViolationError,
        "The assistant already has an open attendance record.",
    ),
    "uq_attendance_open_per_shift": (
        InvariantViolationError,
        "The shift already has an open attendance record.",
    ),
}


def _import_psycopg() -> Any:
    try:
        import psycopg
    except ImportError as exc:  # pragma: no cover - depends on the environment
        raise RuntimeError(
            "PostgreSQL support requires psycopg 3: pip install -r requirements.txt"
        ) from exc
    return psycopg


def translate_db_error(exc: Exception) -> Exception:
    """Map integrity errors raised by the engine to the equivalent domain exception."""
    sqlstate = getattr(exc, "sqlstate", None)
    diag = getattr(exc, "diag", None)
    constraint = getattr(diag, "constraint_name", None) or ""
    primary = getattr(diag, "message_primary", None) or str(exc)

    if sqlstate == CLOSED_MONTH_SQLSTATE:
        return MonthClosureError(primary)
    if sqlstate == "23P01":  # exclusion_violation
        return OverlapError(_OVERLAP_CONSTRAINTS.get(constraint, primary))
    if sqlstate == "23505":  # unique_violation
        error_type, message = _UNIQUE_MESSAGES.get(
            constraint, (InvariantViolationError, f"Duplicate value violates {constraint or 'a unique constraint'}.")
        )
        return error_type(message)
    if sqlstate == "23503":  # foreign_key_violation
        return InvariantViolationError(f"Referenced entity does not exist ({constraint}).")
    if sqlstate in ("23514", "23502"):  # check_violation, not_null_violation
        return InvariantViolationError(f"Database constraint violated ({constraint or primary}).")
    return exc


def _minutes(value: time) -> time:
    """Persist times at minute precision, like the SQLite adapter."""
    return value.replace(second=0, microsecond=0)


def _seconds(value: datetime) -> datetime:
    """Persist timestamps at second precision, like the SQLite adapter."""
    return value.replace(microsecond=0)


class PostgresDatabase:
    """Process-wide PostgreSQL connection with reconnection and error translation."""

    backend = "postgresql"
    # Other processes/replicas may write the same database: shared caches must be refreshed.
    shared = True

    def __init__(
        self,
        database_url: str,
        connect_timeout: int = 5,
        statement_timeout_ms: int = 5000,
        application_name: str = "compulab",
    ) -> None:
        self._psycopg = _import_psycopg()
        from psycopg.conninfo import conninfo_to_dict, make_conninfo
        from psycopg.rows import dict_row

        params = conninfo_to_dict(database_url)
        options = " ".join(
            part
            for part in (
                str(params.get("options", "") or "").strip(),
                f"-c statement_timeout={int(statement_timeout_ms)}" if statement_timeout_ms else "",
            )
            if part
        )
        self._conninfo = make_conninfo(
            database_url,
            connect_timeout=str(int(connect_timeout)),
            application_name=params.get("application_name") or application_name,
            **({"options": options} if options else {}),
        )
        self._row_factory = dict_row
        self._lock = threading.RLock()
        self._tx_depth = 0
        self._conn: Any = None
        with self._lock:
            self._connection()

    # -- connection management -------------------------------------------------

    @property
    def lock(self) -> threading.RLock:
        return self._lock

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """Execute multiple repository mutations in a single atomic transaction."""
        psycopg = self._psycopg
        with self._lock:
            conn = self._connection()
            self._tx_depth += 1
            try:
                with conn.transaction():
                    yield
            except psycopg.Error as exc:
                translated = translate_db_error(exc)
                if translated is exc:
                    raise
                raise translated from exc
            finally:
                self._tx_depth -= 1

    def _connection(self) -> Any:
        conn = self._conn
        if conn is None or conn.closed or conn.broken:
            if conn is not None:
                logger.warning("PostgreSQL connection lost; reconnecting.")
                try:
                    conn.close()
                except Exception:  # noqa: BLE001 - best effort
                    pass
            self._conn = self._psycopg.connect(
                self._conninfo, autocommit=True, row_factory=self._row_factory
            )
        return self._conn

    def run(self, operation: Callable[[Any], T]) -> T:
        """Run ``operation(conn)`` under the lock; reconnect once if the link dropped."""
        psycopg = self._psycopg
        with self._lock:
            for attempt in (1, 2):
                conn = self._connection()
                try:
                    return operation(conn)
                except psycopg.OperationalError:
                    if attempt == 1 and conn.broken and self._tx_depth == 0:
                        continue
                    raise
                except psycopg.Error as exc:
                    translated = translate_db_error(exc)
                    if translated is exc:
                        raise
                    raise translated from exc
            raise AssertionError("unreachable")  # pragma: no cover

    def fetchone(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> dict[str, Any] | None:
        return self.run(lambda conn: conn.execute(sql, params).fetchone())

    def fetchall(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> list[dict[str, Any]]:
        return self.run(lambda conn: conn.execute(sql, params).fetchall())

    def execute(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> None:
        self.run(lambda conn: conn.execute(sql, params))

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    # -- operational helpers -----------------------------------------------------

    def ping(self) -> None:
        """Raise if the database cannot answer a trivial query."""
        self.fetchone("SELECT 1 AS ok")

    def schema_version(self) -> str | None:
        row = self.fetchone("SELECT max(version) AS version FROM schema_migrations")
        return str(row["version"]) if row and row["version"] is not None else None

    @contextmanager
    def init_lock(self) -> Iterator[None]:
        """Serialize seeding/initialization across processes with an advisory lock."""
        with self._lock:
            self.execute("SELECT pg_advisory_lock(%s)", (INIT_LOCK_KEY,))
            try:
                yield
            finally:
                self.execute("SELECT pg_advisory_unlock(%s)", (INIT_LOCK_KEY,))

    # -- same API as SqliteDatabase ---------------------------------------------

    def is_seeded(self) -> bool:
        row = self.fetchone("SELECT EXISTS (SELECT 1 FROM laboratories) AS seeded")
        return bool(row and row["seeded"])

    def clear_all(self) -> None:
        self.execute(f"TRUNCATE {', '.join(APP_TABLES)} RESTART IDENTITY")

    def set_meta(self, key: str, value: Any) -> None:
        from psycopg.types.json import Jsonb

        self.execute(
            "INSERT INTO app_meta (key, value) VALUES (%s, %s) "
            "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()",
            (key, Jsonb(value)),
        )

    def get_meta(self, key: str, default: Any = None) -> Any:
        row = self.fetchone("SELECT value FROM app_meta WHERE key = %s", (key,))
        return default if row is None else row["value"]

    def get_meta_many(self, keys: list[str]) -> dict[str, Any]:
        rows = self.fetchall("SELECT key, value FROM app_meta WHERE key = ANY(%s)", (list(keys),))
        return {row["key"]: row["value"] for row in rows}

    def save_students(self, students: tuple[StudentProfile, ...]) -> None:
        def op(conn: Any) -> None:
            with conn.transaction(), conn.cursor() as cur:
                cur.executemany(
                    "INSERT INTO students (student_id, full_name, email, active) "
                    "VALUES (%s, %s, %s, %s) ON CONFLICT (student_id) DO UPDATE SET "
                    "full_name = EXCLUDED.full_name, email = EXCLUDED.email, active = EXCLUDED.active",
                    [(s.student_id, s.full_name, s.email, s.active) for s in students],
                )

        self.run(op)

    def load_students(self) -> tuple[StudentProfile, ...]:
        rows = self.fetchall(
            "SELECT student_id, full_name, email, active FROM students ORDER BY student_id"
        )
        return tuple(
            StudentProfile(
                student_id=row["student_id"],
                full_name=row["full_name"],
                email=row["email"],
                active=bool(row["active"]),
            )
            for row in rows
        )

    def save_credentials(self, credentials: dict[str, str]) -> None:
        def op(conn: Any) -> None:
            with conn.transaction(), conn.cursor() as cur:
                cur.executemany(
                    "INSERT INTO auth_credentials (user_id, password_hash) VALUES (%s, %s) "
                    "ON CONFLICT (user_id) DO UPDATE SET password_hash = EXCLUDED.password_hash",
                    list(credentials.items()),
                )

        self.run(op)

    def get_password_hash(self, user_id: str) -> str | None:
        row = self.fetchone(
            "SELECT password_hash FROM auth_credentials WHERE user_id = %s", (user_id,)
        )
        return str(row["password_hash"]) if row is not None else None


class PostgresClock:
    """Simulated clock stored in app_meta, shared by every worker and replica.

    Unlike SqliteClock it does not cache the time: each ``now()`` reads the
    stored value, so advancing the demo clock in one process is seen by all.
    """

    _KEY = "clock_iso"

    def __init__(self, db: PostgresDatabase, initial_time: datetime) -> None:
        self._db = db
        if db.get_meta(self._KEY) is None:
            db.set_meta(self._KEY, initial_time.isoformat(timespec="seconds"))

    def now(self) -> datetime:
        stored = self._db.get_meta(self._KEY)
        if stored is None:
            raise RuntimeError("Simulated clock is not initialized (app_meta.clock_iso missing).")
        return datetime.fromisoformat(stored)

    def advance(self, delta: timedelta) -> datetime:
        from psycopg.types.json import Jsonb

        def op(conn: Any) -> datetime:
            with conn.transaction():
                row = conn.execute(
                    "SELECT value FROM app_meta WHERE key = %s FOR UPDATE", (self._KEY,)
                ).fetchone()
                current = datetime.fromisoformat(row["value"]) if row else datetime.min
                new_time = current + delta
                conn.execute(
                    "UPDATE app_meta SET value = %s, updated_at = now() WHERE key = %s",
                    (Jsonb(new_time.isoformat(timespec="seconds")), self._KEY),
                )
                return new_time

        return self._db.run(op)

    def set_time(self, new_time: datetime) -> None:
        self._db.set_meta(self._KEY, new_time.isoformat(timespec="seconds"))

    set_now = set_time


class PostgresCoordinatorRepository:
    """PostgreSQL store for Coordinator entities."""

    def __init__(self, db: PostgresDatabase) -> None:
        self._db = db

    @staticmethod
    def _from_row(row: dict[str, Any]) -> Coordinator:
        return Coordinator(
            coordinator_id=row["coordinator_id"],
            full_name=row["full_name"],
            role=CoordinatorRole(row["role"]),
            assigned_lab_id=row["assigned_lab_id"],
            email=row["email"],
        )

    def get_by_id(self, coordinator_id: str) -> Coordinator | None:
        row = self._db.fetchone(
            "SELECT * FROM coordinators WHERE coordinator_id = %s", (coordinator_id,)
        )
        return self._from_row(row) if row else None

    def list_by_role(self, role: CoordinatorRole) -> list[Coordinator]:
        rows = self._db.fetchall(
            "SELECT * FROM coordinators WHERE role = %s ORDER BY coordinator_id", (role.value,)
        )
        return [self._from_row(r) for r in rows]

    def save(self, coordinator: Coordinator) -> None:
        self._db.execute(
            "INSERT INTO coordinators (coordinator_id, full_name, role, assigned_lab_id, email) "
            "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (coordinator_id) DO UPDATE SET "
            "full_name = EXCLUDED.full_name, role = EXCLUDED.role, "
            "assigned_lab_id = EXCLUDED.assigned_lab_id, email = EXCLUDED.email, updated_at = now()",
            (
                coordinator.coordinator_id,
                coordinator.full_name,
                coordinator.role.value,
                coordinator.assigned_lab_id,
                coordinator.email,
            ),
        )


class PostgresLaboratoryRepository:
    """PostgreSQL store for Laboratory entities."""

    def __init__(self, db: PostgresDatabase) -> None:
        self._db = db

    @staticmethod
    def _from_row(row: dict[str, Any]) -> Laboratory:
        return Laboratory(
            lab_id=row["lab_id"],
            name=row["name"],
            campus=row["campus"],
            total_machines=int(row["capacity"]),
        )

    def get_by_id(self, lab_id: str) -> Laboratory | None:
        row = self._db.fetchone("SELECT * FROM laboratories WHERE lab_id = %s", (lab_id,))
        return self._from_row(row) if row else None

    def list_all(self) -> list[Laboratory]:
        rows = self._db.fetchall("SELECT * FROM laboratories ORDER BY seq")
        return [self._from_row(r) for r in rows]

    def save(self, laboratory: Laboratory) -> None:
        self._db.execute(
            "INSERT INTO laboratories (lab_id, name, campus, capacity) VALUES (%s, %s, %s, %s) "
            "ON CONFLICT (lab_id) DO UPDATE SET name = EXCLUDED.name, campus = EXCLUDED.campus, "
            "capacity = EXCLUDED.capacity, updated_at = now()",
            (laboratory.lab_id, laboratory.name, laboratory.campus, laboratory.total_machines),
        )


class PostgresAssistantRepository:
    """PostgreSQL store for Assistant entities (availability in its own table)."""

    def __init__(self, db: PostgresDatabase) -> None:
        self._db = db

    def _hydrate(self, rows: list[dict[str, Any]]) -> list[Assistant]:
        if not rows:
            return []
        ids = [row["assistant_id"] for row in rows]
        blocks: dict[str, list[AvailabilityBlock]] = {assistant_id: [] for assistant_id in ids}
        for block in self._db.fetchall(
            "SELECT assistant_id, lab_id, weekday, start_time, end_time "
            "FROM assistant_availability WHERE assistant_id = ANY(%s) "
            "ORDER BY assistant_id, position",
            (ids,),
        ):
            blocks[block["assistant_id"]].append(
                AvailabilityBlock(
                    lab_id=block["lab_id"],
                    weekday=int(block["weekday"]),
                    start_time=block["start_time"],
                    end_time=block["end_time"],
                )
            )
        return [
            Assistant(
                assistant_id=row["assistant_id"],
                student_id=row["student_id"],
                full_name=row["full_name"],
                category=AssistantCategory(row["category"]),
                weekly_hours_cap=Decimal(row["weekly_hours_cap"]),
                status=AssistantStatus(row["status"]),
                availability=tuple(blocks[row["assistant_id"]]),
                email=row["email"],
            )
            for row in rows
        ]

    def get_by_id(self, assistant_id: str) -> Assistant | None:
        row = self._db.fetchone("SELECT * FROM assistants WHERE assistant_id = %s", (assistant_id,))
        return self._hydrate([row])[0] if row else None

    def list_active(self) -> list[Assistant]:
        return self._hydrate(
            self._db.fetchall(
                "SELECT * FROM assistants WHERE status = %s ORDER BY assistant_id",
                (AssistantStatus.ACTIVE.value,),
            )
        )

    def list_all(self) -> list[Assistant]:
        return self._hydrate(self._db.fetchall("SELECT * FROM assistants ORDER BY assistant_id"))

    def save(self, assistant: Assistant) -> None:
        def op(conn: Any) -> None:
            with conn.transaction():
                conn.execute(
                    "INSERT INTO assistants (assistant_id, student_id, full_name, category, "
                    "weekly_hours_cap, status, email) VALUES (%s, %s, %s, %s, %s, %s, %s) "
                    "ON CONFLICT (assistant_id) DO UPDATE SET student_id = EXCLUDED.student_id, "
                    "full_name = EXCLUDED.full_name, category = EXCLUDED.category, "
                    "weekly_hours_cap = EXCLUDED.weekly_hours_cap, status = EXCLUDED.status, "
                    "email = EXCLUDED.email, updated_at = now()",
                    (
                        assistant.assistant_id,
                        assistant.student_id,
                        assistant.full_name,
                        assistant.category.value,
                        assistant.weekly_hours_cap,
                        assistant.status.value,
                        assistant.email,
                    ),
                )
                conn.execute(
                    "DELETE FROM assistant_availability WHERE assistant_id = %s",
                    (assistant.assistant_id,),
                )
                if assistant.availability:
                    with conn.cursor() as cur:
                        cur.executemany(
                            "INSERT INTO assistant_availability "
                            "(assistant_id, position, lab_id, weekday, start_time, end_time) "
                            "VALUES (%s, %s, %s, %s, %s, %s)",
                            [
                                (
                                    assistant.assistant_id,
                                    position,
                                    block.lab_id,
                                    block.weekday,
                                    _minutes(block.start_time),
                                    _minutes(block.end_time),
                                )
                                for position, block in enumerate(assistant.availability)
                            ],
                        )

        self._db.run(op)


class PostgresShiftRepository:
    """PostgreSQL store for Shift entities."""

    def __init__(self, db: PostgresDatabase) -> None:
        self._db = db

    @staticmethod
    def _from_row(row: dict[str, Any]) -> Shift:
        return Shift(
            shift_id=row["shift_id"],
            lab_id=row["lab_id"],
            assistant_id=row["assistant_id"],
            slot=TimeSlot(
                day_date=row["day_date"],
                start_time=row["start_time"],
                end_time=row["end_time"],
            ),
            status=ShiftStatus(row["status"]),
            accepted_outside_availability=bool(row["accepted_outside_availability"]),
        )

    def get_by_id(self, shift_id: str) -> Shift | None:
        row = self._db.fetchone("SELECT * FROM shifts WHERE shift_id = %s", (shift_id,))
        return self._from_row(row) if row else None

    def list_by_lab_and_date(self, lab_id: str, day_date: date) -> list[Shift]:
        rows = self._db.fetchall(
            "SELECT * FROM shifts WHERE lab_id = %s AND day_date = %s "
            "ORDER BY start_time, shift_id",
            (lab_id, day_date),
        )
        return [self._from_row(r) for r in rows]

    def list_by_assistant_and_week(
        self, assistant_id: str, iso_year: int, iso_week: int
    ) -> list[Shift]:
        monday = date.fromisocalendar(iso_year, iso_week, 1)
        rows = self._db.fetchall(
            "SELECT * FROM shifts WHERE assistant_id = %s AND day_date BETWEEN %s AND %s "
            "ORDER BY day_date, start_time, shift_id",
            (assistant_id, monday, monday + timedelta(days=6)),
        )
        return [self._from_row(r) for r in rows]

    def list_scheduled_ended_by(self, moment: datetime) -> list[Shift]:
        rows = self._db.fetchall(
            "SELECT * FROM shifts WHERE status = %s AND day_date <= %s "
            "ORDER BY day_date, end_time, shift_id",
            (ShiftStatus.SCHEDULED.value, moment.date()),
        )
        shifts = [self._from_row(r) for r in rows]
        return sorted(
            (s for s in shifts if s.slot.end_datetime() <= moment),
            key=lambda s: (s.slot.end_datetime(), s.shift_id),
        )

    def insert(self, shift: Shift) -> None:
        """Insert a new shift without overwriting an existing one."""
        self._db.execute(
            "INSERT INTO shifts (shift_id, lab_id, assistant_id, day_date, start_time, end_time, "
            "status, accepted_outside_availability) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (
                shift.shift_id,
                shift.lab_id,
                shift.assistant_id,
                shift.slot.day_date,
                _minutes(shift.slot.start_time),
                _minutes(shift.slot.end_time),
                shift.status.value,
                shift.accepted_outside_availability,
            ),
        )

    def save(self, shift: Shift) -> None:
        self._db.execute(
            "INSERT INTO shifts (shift_id, lab_id, assistant_id, day_date, start_time, end_time, "
            "status, accepted_outside_availability) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (shift_id) DO UPDATE SET lab_id = EXCLUDED.lab_id, "
            "assistant_id = EXCLUDED.assistant_id, day_date = EXCLUDED.day_date, "
            "start_time = EXCLUDED.start_time, end_time = EXCLUDED.end_time, "
            "status = EXCLUDED.status, "
            "accepted_outside_availability = EXCLUDED.accepted_outside_availability, "
            "updated_at = now()",
            (
                shift.shift_id,
                shift.lab_id,
                shift.assistant_id,
                shift.slot.day_date,
                _minutes(shift.slot.start_time),
                _minutes(shift.slot.end_time),
                shift.status.value,
                shift.accepted_outside_availability,
            ),
        )


class PostgresMachineRepository:
    """PostgreSQL store for Machine entities."""

    def __init__(self, db: PostgresDatabase) -> None:
        self._db = db

    @staticmethod
    def _from_row(row: dict[str, Any]) -> Machine:
        return Machine(
            machine_id=row["machine_id"],
            lab_id=row["lab_id"],
            code=row["code"],
            status=MachineStatus(row["status"]),
        )

    def get_by_id(self, machine_id: str) -> Machine | None:
        row = self._db.fetchone("SELECT * FROM machines WHERE machine_id = %s", (machine_id,))
        return self._from_row(row) if row else None

    def list_by_lab(self, lab_id: str) -> list[Machine]:
        rows = self._db.fetchall(
            "SELECT * FROM machines WHERE lab_id = %s ORDER BY machine_id", (lab_id,)
        )
        return [self._from_row(r) for r in rows]

    def save(self, machine: Machine) -> None:
        self._db.execute(
            "INSERT INTO machines (machine_id, lab_id, code, status) VALUES (%s, %s, %s, %s) "
            "ON CONFLICT (machine_id) DO UPDATE SET lab_id = EXCLUDED.lab_id, "
            "code = EXCLUDED.code, status = EXCLUDED.status, updated_at = now()",
            (machine.machine_id, machine.lab_id, machine.code, machine.status.value),
        )


class PostgresReservationRepository:
    """PostgreSQL store for Reservation entities."""

    def __init__(self, db: PostgresDatabase) -> None:
        self._db = db

    @staticmethod
    def _from_row(row: dict[str, Any]) -> Reservation:
        return Reservation(
            reservation_id=row["reservation_id"],
            lab_id=row["lab_id"],
            machine_id=row["machine_id"],
            student_id=row["student_id"],
            slot=TimeSlot(
                day_date=row["day_date"],
                start_time=row["start_time"],
                end_time=row["end_time"],
            ),
            status=ReservationStatus(row["status"]),
            created_at=row["created_at"],
        )

    def get_by_id(self, reservation_id: str) -> Reservation | None:
        row = self._db.fetchone(
            "SELECT * FROM reservations WHERE reservation_id = %s", (reservation_id,)
        )
        return self._from_row(row) if row else None

    def list_by_machine_and_date(self, machine_id: str, day_date: date) -> list[Reservation]:
        rows = self._db.fetchall(
            "SELECT * FROM reservations WHERE machine_id = %s AND day_date = %s "
            "ORDER BY start_time, reservation_id",
            (machine_id, day_date),
        )
        return [self._from_row(r) for r in rows]

    def list_by_student(self, student_id: str) -> list[Reservation]:
        rows = self._db.fetchall(
            "SELECT * FROM reservations WHERE student_id = %s "
            "ORDER BY day_date, start_time, reservation_id",
            (student_id,),
        )
        return [self._from_row(r) for r in rows]

    def list_active_before(self, cutoff: datetime) -> list[Reservation]:
        rows = self._db.fetchall(
            "SELECT * FROM reservations WHERE status = %s AND day_date + start_time < %s "
            "ORDER BY day_date, start_time, reservation_id",
            (ReservationStatus.ACTIVE.value, cutoff),
        )
        return [self._from_row(r) for r in rows]

    def list_all(self) -> list[Reservation]:
        rows = self._db.fetchall(
            "SELECT * FROM reservations ORDER BY day_date, start_time, reservation_id"
        )
        return [self._from_row(r) for r in rows]

    def insert(self, reservation: Reservation) -> None:
        """Insert a new reservation without overwriting an existing one."""
        self._db.execute(
            "INSERT INTO reservations (reservation_id, student_id, lab_id, machine_id, day_date, "
            "start_time, end_time, status, created_at) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (
                reservation.reservation_id,
                reservation.student_id,
                reservation.lab_id,
                reservation.machine_id,
                reservation.slot.day_date,
                _minutes(reservation.slot.start_time),
                _minutes(reservation.slot.end_time),
                reservation.status.value,
                _seconds(reservation.created_at),
            ),
        )

    def save(self, reservation: Reservation) -> None:
        self._db.execute(
            "INSERT INTO reservations (reservation_id, student_id, lab_id, machine_id, day_date, "
            "start_time, end_time, status, created_at) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (reservation_id) DO UPDATE SET student_id = EXCLUDED.student_id, "
            "lab_id = EXCLUDED.lab_id, machine_id = EXCLUDED.machine_id, "
            "day_date = EXCLUDED.day_date, start_time = EXCLUDED.start_time, "
            "end_time = EXCLUDED.end_time, status = EXCLUDED.status, "
            "created_at = EXCLUDED.created_at, updated_at = now()",
            (
                reservation.reservation_id,
                reservation.student_id,
                reservation.lab_id,
                reservation.machine_id,
                reservation.slot.day_date,
                _minutes(reservation.slot.start_time),
                _minutes(reservation.slot.end_time),
                reservation.status.value,
                _seconds(reservation.created_at),
            ),
        )


class PostgresAttendanceRepository:
    """PostgreSQL store for AttendanceRecord entities."""

    def __init__(self, db: PostgresDatabase) -> None:
        self._db = db

    @staticmethod
    def _from_row(row: dict[str, Any]) -> AttendanceRecord:
        return AttendanceRecord(
            record_id=row["record_id"],
            shift_id=row["shift_id"],
            assistant_id=row["assistant_id"],
            lab_id=row["lab_id"],
            check_in=row["check_in"],
            check_out=row["check_out"],
        )

    def get_by_id(self, record_id: str) -> AttendanceRecord | None:
        row = self._db.fetchone(
            "SELECT * FROM attendance_records WHERE record_id = %s", (record_id,)
        )
        return self._from_row(row) if row else None

    def list_by_month(self, year: int, month: int) -> list[AttendanceRecord]:
        start = datetime(year, month, 1)
        end = datetime(year + 1, 1, 1) if month == 12 else datetime(year, month + 1, 1)
        rows = self._db.fetchall(
            "SELECT * FROM attendance_records WHERE check_in >= %s AND check_in < %s "
            "ORDER BY check_in, record_id",
            (start, end),
        )
        return [self._from_row(r) for r in rows]

    def list_by_assistant(self, assistant_id: str) -> list[AttendanceRecord]:
        rows = self._db.fetchall(
            "SELECT * FROM attendance_records WHERE assistant_id = %s ORDER BY check_in, record_id",
            (assistant_id,),
        )
        return [self._from_row(r) for r in rows]

    def insert(self, record: AttendanceRecord) -> None:
        """Insert a new attendance record without overwriting an existing one."""
        self._db.execute(
            "INSERT INTO attendance_records (record_id, shift_id, assistant_id, lab_id, "
            "check_in, check_out) VALUES (%s, %s, %s, %s, %s, %s)",
            (
                record.record_id,
                record.shift_id,
                record.assistant_id,
                record.lab_id,
                _seconds(record.check_in),
                _seconds(record.check_out) if record.check_out else None,
            ),
        )

    def save(self, record: AttendanceRecord) -> None:
        self._db.execute(
            "INSERT INTO attendance_records (record_id, shift_id, assistant_id, lab_id, "
            "check_in, check_out) VALUES (%s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (record_id) DO UPDATE SET shift_id = EXCLUDED.shift_id, "
            "assistant_id = EXCLUDED.assistant_id, lab_id = EXCLUDED.lab_id, "
            "check_in = EXCLUDED.check_in, check_out = EXCLUDED.check_out, updated_at = now()",
            (
                record.record_id,
                record.shift_id,
                record.assistant_id,
                record.lab_id,
                _seconds(record.check_in),
                _seconds(record.check_out) if record.check_out else None,
            ),
        )


class PostgresTariffPolicyRepository:
    """PostgreSQL store for TariffPolicy value objects."""

    def __init__(self, db: PostgresDatabase) -> None:
        self._db = db

    @staticmethod
    def _from_row(row: dict[str, Any]) -> TariffPolicy:
        currency = row["currency"]
        return TariffPolicy(
            policy_id=row["policy_id"],
            effective_from=row["effective_from"],
            rate_cat_a=Money(Decimal(row["rate_cat_a"]), currency),
            rate_cat_b=Money(Decimal(row["rate_cat_b"]), currency),
            surcharge_percent=Decimal(row["surcharge_percent"]),
        )

    def get_effective_for(self, target_date: date) -> TariffPolicy | None:
        row = self._db.fetchone(
            "SELECT * FROM tariff_policies WHERE effective_from <= %s "
            "ORDER BY effective_from DESC LIMIT 1",
            (target_date,),
        )
        return self._from_row(row) if row else None

    def save(self, policy: TariffPolicy) -> None:
        self._db.execute(
            "INSERT INTO tariff_policies (policy_id, effective_from, rate_cat_a, rate_cat_b, "
            "currency, surcharge_percent) VALUES (%s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (policy_id) DO UPDATE SET effective_from = EXCLUDED.effective_from, "
            "rate_cat_a = EXCLUDED.rate_cat_a, rate_cat_b = EXCLUDED.rate_cat_b, "
            "currency = EXCLUDED.currency, surcharge_percent = EXCLUDED.surcharge_percent",
            (
                policy.policy_id,
                policy.effective_from,
                policy.rate_cat_a.amount,
                policy.rate_cat_b.amount,
                policy.rate_cat_a.currency,
                policy.surcharge_percent,
            ),
        )


class PostgresMonthlyClosureRepository:
    """PostgreSQL store for immutable MonthlyClosure aggregates.

    A closure is written once (header + lines in one transaction). Saving the
    same month again raises MonthClosureError: the engine forbids updates.
    """

    def __init__(self, db: PostgresDatabase) -> None:
        self._db = db

    def get_by_month(self, year: int, month: int) -> MonthlyClosure | None:
        def op(conn: Any) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
            header = conn.execute(
                "SELECT * FROM monthly_closures WHERE year = %s AND month = %s", (year, month)
            ).fetchone()
            if header is None:
                return None, []
            lines = conn.execute(
                "SELECT * FROM payroll_lines WHERE year = %s AND month = %s ORDER BY line_no",
                (year, month),
            ).fetchall()
            return header, lines

        header, line_rows = self._db.run(op)
        if header is None:
            return None
        tariff_currency = header["tariff_currency"]
        policy = TariffPolicy(
            policy_id=header["tariff_policy_id"],
            effective_from=header["tariff_effective_from"],
            rate_cat_a=Money(Decimal(header["tariff_rate_cat_a"]), tariff_currency),
            rate_cat_b=Money(Decimal(header["tariff_rate_cat_b"]), tariff_currency),
            surcharge_percent=Decimal(header["tariff_surcharge_percent"]),
        )
        lines = tuple(
            MonthlyPayrollLine(
                assistant_id=row["assistant_id"],
                assistant_name=row["assistant_name"],
                category=AssistantCategory(row["category"]),
                regular_hours=Decimal(row["regular_hours"]),
                surcharge_hours=Decimal(row["surcharge_hours"]),
                unpaid_excess_hours=Decimal(row["unpaid_excess_hours"]),
                base_rate=Money(Decimal(row["base_rate"]), row["currency"]),
                surcharge_rate=Money(Decimal(row["surcharge_rate"]), row["currency"]),
                total_pay=Money(Decimal(row["total_pay"]), row["currency"]),
                student_id=row.get("student_id", ""),
            )
            for row in line_rows
        )
        return MonthlyClosure(
            year=int(header["year"]),
            month=int(header["month"]),
            closed_at=header["closed_at"],
            closed_by=header["closed_by"],
            tariff_policy=policy,
            lines=lines,
            total_payout=Money(Decimal(header["total_payout"]), header["currency"]),
            total_excess_hours=Decimal(header["total_excess_hours"]),
            export_reference=header["export_reference"],
        )

    def save(self, closure: MonthlyClosure) -> None:
        policy = closure.tariff_policy

        def op(conn: Any) -> None:
            with conn.transaction():
                conn.execute(
                    "INSERT INTO monthly_closures (year, month, closed_at, closed_by, "
                    "export_reference, total_payout, currency, total_excess_hours, "
                    "tariff_policy_id, tariff_effective_from, tariff_rate_cat_a, "
                    "tariff_rate_cat_b, tariff_currency, tariff_surcharge_percent) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (
                        closure.year,
                        closure.month,
                        _seconds(closure.closed_at),
                        closure.closed_by,
                        closure.export_reference,
                        closure.total_payout.amount,
                        closure.total_payout.currency,
                        closure.total_excess_hours,
                        policy.policy_id,
                        policy.effective_from,
                        policy.rate_cat_a.amount,
                        policy.rate_cat_b.amount,
                        policy.rate_cat_a.currency,
                        policy.surcharge_percent,
                    ),
                )
                if closure.lines:
                    with conn.cursor() as cur:
                        cur.executemany(
                            "INSERT INTO payroll_lines (year, month, line_no, assistant_id, "
                            "student_id, assistant_name, category, regular_hours, surcharge_hours, "
                            "unpaid_excess_hours, base_rate, surcharge_rate, total_pay, currency) "
                            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                            [
                                (
                                    closure.year,
                                    closure.month,
                                    line_no,
                                    line.assistant_id,
                                    line.student_id,
                                    line.assistant_name,
                                    line.category.value,
                                    line.regular_hours,
                                    line.surcharge_hours,
                                    line.unpaid_excess_hours,
                                    line.base_rate.amount,
                                    line.surcharge_rate.amount,
                                    line.total_pay.amount,
                                    line.total_pay.currency,
                                )
                                for line_no, line in enumerate(closure.lines)
                            ],
                        )

        self._db.run(op)


class PostgresNotificationAdapter:
    """PostgreSQL-backed notification adapter shared across Gunicorn workers."""

    def __init__(self, db: PostgresDatabase) -> None:
        self._db = db

    def notify(self, recipient_id: str, subject: str, body: str) -> None:
        self._db.execute(
            "INSERT INTO notifications (recipient_id, subject, body) VALUES (%s, %s, %s)",
            (recipient_id, subject, body),
        )

    @property
    def sent(self) -> list[SentNotification]:
        rows = self._db.fetchall(
            "SELECT recipient_id, subject, body FROM notifications ORDER BY id"
        )
        return [
            SentNotification(
                recipient_id=row["recipient_id"],
                subject=row["subject"],
                body=row["body"],
            )
            for row in rows
        ]

    def list_for_recipient(self, recipient_id: str) -> list[SentNotification]:
        rows = self._db.fetchall(
            "SELECT recipient_id, subject, body FROM notifications "
            "WHERE recipient_id = %s ORDER BY id",
            (recipient_id,),
        )
        return [
            SentNotification(
                recipient_id=row["recipient_id"],
                subject=row["subject"],
                body=row["body"],
            )
            for row in rows
        ]

    for_recipient = list_for_recipient

    def clear(self) -> None:
        self._db.execute("DELETE FROM notifications")
