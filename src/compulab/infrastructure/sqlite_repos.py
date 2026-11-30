"""SQLite repository implementations and database manager for CompuLab."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime, time
from decimal import Decimal
import json
from pathlib import Path
import sqlite3
import threading
from typing import Any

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
    InvariantViolationError,
    MonthClosureError,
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


_MISSING = object()


class SqliteDatabase:
    """Thread-safe SQLite connection and schema manager."""

    backend = "sqlite"
    # A SQLite file belongs to a single process: no cross-process cache refresh needed.
    shared = False

    def __init__(self, db_path: Path | str) -> None:
        self._is_memory = str(db_path) == ":memory:"
        self._db_path = str(db_path)
        if not self._is_memory:
            Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._tx_depth = 0
        self._conn = sqlite3.connect(self._db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            if not self._is_memory:
                self._conn.execute("PRAGMA journal_mode = WAL")
            self._conn.execute("PRAGMA foreign_keys = ON")
        self.init_schema()

    @property
    def lock(self) -> threading.RLock:
        return self._lock

    @property
    def conn(self) -> sqlite3.Connection:
        return self._conn

    def commit_if_autocommit(self) -> None:
        """Commit immediately unless an outer UnitOfWork transaction is active."""
        if self._tx_depth == 0:
            self._conn.commit()

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """Execute multiple repository mutations in a single atomic SQLite transaction."""
        with self._lock:
            outer = self._tx_depth == 0
            if outer and not self._conn.in_transaction:
                self._conn.execute("BEGIN")
            self._tx_depth += 1
            try:
                yield
            except BaseException:
                self._tx_depth -= 1
                if outer and self._conn.in_transaction:
                    self._conn.rollback()
                raise
            else:
                self._tx_depth -= 1
                if outer and self._conn.in_transaction:
                    self._conn.commit()

    def init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS laboratories (
                    lab_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    campus TEXT NOT NULL,
                    capacity INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS coordinators (
                    coordinator_id TEXT PRIMARY KEY,
                    full_name TEXT NOT NULL,
                    role TEXT NOT NULL,
                    assigned_lab_id TEXT REFERENCES laboratories(lab_id) ON DELETE RESTRICT,
                    email TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS assistants (
                    assistant_id TEXT PRIMARY KEY,
                    student_id TEXT NOT NULL,
                    full_name TEXT NOT NULL,
                    category TEXT NOT NULL,
                    weekly_hours_cap TEXT NOT NULL,
                    status TEXT NOT NULL,
                    availability_json TEXT NOT NULL,
                    email TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS machines (
                    machine_id TEXT PRIMARY KEY,
                    lab_id TEXT NOT NULL REFERENCES laboratories(lab_id) ON DELETE RESTRICT,
                    code TEXT NOT NULL,
                    status TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS shifts (
                    shift_id TEXT PRIMARY KEY,
                    lab_id TEXT NOT NULL REFERENCES laboratories(lab_id) ON DELETE RESTRICT,
                    assistant_id TEXT NOT NULL REFERENCES assistants(assistant_id) ON DELETE RESTRICT,
                    day_date TEXT NOT NULL,
                    start_time TEXT NOT NULL,
                    end_time TEXT NOT NULL,
                    status TEXT NOT NULL,
                    accepted_outside_availability INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS reservations (
                    reservation_id TEXT PRIMARY KEY,
                    student_id TEXT NOT NULL,
                    lab_id TEXT NOT NULL REFERENCES laboratories(lab_id) ON DELETE RESTRICT,
                    machine_id TEXT NOT NULL REFERENCES machines(machine_id) ON DELETE RESTRICT,
                    day_date TEXT NOT NULL,
                    start_time TEXT NOT NULL,
                    end_time TEXT NOT NULL,
                    status TEXT NOT NULL,
                    checked_in_at TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS attendance_records (
                    record_id TEXT PRIMARY KEY,
                    shift_id TEXT NOT NULL REFERENCES shifts(shift_id) ON DELETE RESTRICT,
                    assistant_id TEXT NOT NULL REFERENCES assistants(assistant_id) ON DELETE RESTRICT,
                    lab_id TEXT NOT NULL REFERENCES laboratories(lab_id) ON DELETE RESTRICT,
                    check_in TEXT NOT NULL,
                    check_out TEXT
                );

                CREATE TABLE IF NOT EXISTS tariff_policies (
                    policy_id TEXT PRIMARY KEY,
                    effective_from TEXT NOT NULL,
                    rate_cat_a TEXT NOT NULL,
                    rate_cat_b TEXT NOT NULL,
                    currency TEXT NOT NULL,
                    surcharge_percent TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS monthly_closures (
                    year INTEGER NOT NULL,
                    month INTEGER NOT NULL,
                    tariff_policy_id TEXT REFERENCES tariff_policies(policy_id) ON DELETE RESTRICT,
                    payload_json TEXT NOT NULL,
                    PRIMARY KEY (year, month)
                );

                CREATE TABLE IF NOT EXISTS students (
                    student_id TEXT PRIMARY KEY,
                    full_name TEXT NOT NULL,
                    email TEXT NOT NULL,
                    active INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS auth_credentials (
                    user_id TEXT PRIMARY KEY,
                    password_hash TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS app_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS notifications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    recipient_id TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    body TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_notifications_recipient
                    ON notifications (recipient_id, id);
                """
            )
            for table in ("coordinators", "assistants"):
                cols = {
                    row["name"]
                    for row in self._conn.execute(f"PRAGMA table_info({table})").fetchall()
                }
                if "email" not in cols:
                    self._conn.execute(
                        f"ALTER TABLE {table} ADD COLUMN email TEXT NOT NULL DEFAULT ''"
                    )
            # Files created before the column existed: add it (existing shifts were
            # all stored without the flag, so FALSE is the only value we can assume).
            shift_cols = {
                row["name"] for row in self._conn.execute("PRAGMA table_info(shifts)").fetchall()
            }
            if "accepted_outside_availability" not in shift_cols:
                self._conn.execute(
                    "ALTER TABLE shifts ADD COLUMN accepted_outside_availability "
                    "INTEGER NOT NULL DEFAULT 0"
                )
            closure_cols = {
                row["name"]
                for row in self._conn.execute("PRAGMA table_info(monthly_closures)").fetchall()
            }
            if "tariff_policy_id" not in closure_cols:
                self._conn.execute(
                    "ALTER TABLE monthly_closures ADD COLUMN tariff_policy_id TEXT"
                )
            self._conn.commit()

    def ping(self) -> None:
        """Raise if the database cannot answer a trivial query."""
        with self._lock:
            self._conn.execute("SELECT 1").fetchone()

    def schema_version(self) -> str | None:
        """SQLite schema is created in code (init_schema); it has no migration version."""
        return None

    @contextmanager
    def init_lock(self) -> Iterator[None]:
        """Serialize initialization/seeding (single process: the connection lock)."""
        with self._lock:
            yield

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def is_seeded(self) -> bool:
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) AS cnt FROM laboratories").fetchone()
            return bool(row and row["cnt"] > 0)

    def clear_all(self) -> None:
        # Delete child tables before parent tables so PRAGMA foreign_keys = ON holds.
        tables = (
            "notifications",
            "attendance_records",
            "reservations",
            "shifts",
            "machines",
            "monthly_closures",
            "coordinators",
            "assistants",
            "laboratories",
            "tariff_policies",
            "students",
            "auth_credentials",
            "app_meta",
        )
        with self._lock:
            for table in tables:
                self._conn.execute(f"DELETE FROM {table}")
            self.commit_if_autocommit()

    def set_meta(self, key: str, value: Any) -> None:
        encoded = json.dumps(value)
        with self._lock:
            self._conn.execute(
                "INSERT INTO app_meta (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, encoded),
            )
            self.commit_if_autocommit()

    def get_meta(self, key: str, default: Any = None) -> Any:
        with self._lock:
            row = self._conn.execute(
                "SELECT value FROM app_meta WHERE key = ?",
                (key,),
            ).fetchone()
            if row is None:
                return default
            return json.loads(row["value"])

    def get_meta_many(self, keys: list[str]) -> dict[str, Any]:
        with self._lock:
            return {
                key: value
                for key in keys
                if (value := self.get_meta(key, _MISSING)) is not _MISSING
            }

    def save_students(self, students: tuple[StudentProfile, ...]) -> None:
        with self._lock:
            self._conn.executemany(
                "INSERT INTO students (student_id, full_name, email, active) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(student_id) DO UPDATE SET full_name = excluded.full_name, "
                "email = excluded.email, active = excluded.active",
                [
                    (s.student_id, s.full_name, s.email, 1 if s.active else 0)
                    for s in students
                ],
            )
            self.commit_if_autocommit()

    def load_students(self) -> tuple[StudentProfile, ...]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT student_id, full_name, email, active FROM students ORDER BY student_id"
            ).fetchall()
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
        with self._lock:
            self._conn.executemany(
                "INSERT INTO auth_credentials (user_id, password_hash) VALUES (?, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET password_hash = excluded.password_hash",
                list(credentials.items()),
            )
            self.commit_if_autocommit()

    def get_password_hash(self, user_id: str) -> str | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT password_hash FROM auth_credentials WHERE user_id = ?",
                (user_id,),
            ).fetchone()
            return str(row["password_hash"]) if row is not None else None


class SqliteClock:
    """Simulated clock backed by SQLite app_meta so clock changes survive restarts."""

    def __init__(self, db: SqliteDatabase, initial_time: datetime) -> None:
        self._db = db
        stored = db.get_meta("clock_iso")
        if stored:
            self._now = datetime.fromisoformat(stored)
        else:
            self._now = initial_time
            db.set_meta("clock_iso", self._now.isoformat(timespec="seconds"))

    def now(self) -> datetime:
        return self._now

    def advance(self, delta: Any) -> datetime:
        self._now = self._now + delta
        self._db.set_meta("clock_iso", self._now.isoformat(timespec="seconds"))
        return self._now

    def set_now(self, new_time: datetime) -> None:
        self._now = new_time
        self._db.set_meta("clock_iso", self._now.isoformat(timespec="seconds"))

    # Same name as FakeClock.set_time, used by POST /api/clock/advance {iso_datetime}.
    set_time = set_now


class SqliteCoordinatorRepository:
    """SQLite store for Coordinator entities."""

    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    @staticmethod
    def _from_row(row: sqlite3.Row) -> Coordinator:
        return Coordinator(
            coordinator_id=row["coordinator_id"],
            full_name=row["full_name"],
            role=CoordinatorRole(row["role"]),
            assigned_lab_id=row["assigned_lab_id"],
            email=row["email"] if "email" in row.keys() else "",
        )

    def get_by_id(self, coordinator_id: str) -> Coordinator | None:
        with self._db.lock:
            row = self._db.conn.execute(
                "SELECT * FROM coordinators WHERE coordinator_id = ?",
                (coordinator_id,),
            ).fetchone()
            return self._from_row(row) if row else None

    def list_by_role(self, role: CoordinatorRole) -> list[Coordinator]:
        with self._db.lock:
            rows = self._db.conn.execute(
                "SELECT * FROM coordinators WHERE role = ? ORDER BY coordinator_id",
                (role.value,),
            ).fetchall()
            return [self._from_row(r) for r in rows]

    def save(self, coordinator: Coordinator) -> None:
        with self._db.lock:
            self._db.conn.execute(
                "INSERT INTO coordinators (coordinator_id, full_name, role, assigned_lab_id, email) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(coordinator_id) DO UPDATE SET full_name = excluded.full_name, "
                "role = excluded.role, assigned_lab_id = excluded.assigned_lab_id, "
                "email = excluded.email",
                (
                    coordinator.coordinator_id,
                    coordinator.full_name,
                    coordinator.role.value,
                    coordinator.assigned_lab_id,
                    coordinator.email,
                ),
            )
            self._db.commit_if_autocommit()


class SqliteLaboratoryRepository:
    """SQLite store for Laboratory entities."""

    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    @staticmethod
    def _from_row(row: sqlite3.Row) -> Laboratory:
        return Laboratory(
            lab_id=row["lab_id"],
            name=row["name"],
            campus=row["campus"],
            total_machines=int(row["capacity"]),
        )

    def get_by_id(self, lab_id: str) -> Laboratory | None:
        with self._db.lock:
            row = self._db.conn.execute(
                "SELECT * FROM laboratories WHERE lab_id = ?",
                (lab_id,),
            ).fetchone()
            return self._from_row(row) if row else None

    def list_all(self) -> list[Laboratory]:
        with self._db.lock:
            rows = self._db.conn.execute(
                "SELECT * FROM laboratories ORDER BY rowid"
            ).fetchall()
            return [self._from_row(r) for r in rows]

    def save(self, laboratory: Laboratory) -> None:
        with self._db.lock:
            self._db.conn.execute(
                "INSERT INTO laboratories (lab_id, name, campus, capacity) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(lab_id) DO UPDATE SET name = excluded.name, "
                "campus = excluded.campus, capacity = excluded.capacity",
                (
                    laboratory.lab_id,
                    laboratory.name,
                    laboratory.campus,
                    laboratory.total_machines,
                ),
            )
            self._db.commit_if_autocommit()


class SqliteAssistantRepository:
    """SQLite store for Assistant entities."""

    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    @staticmethod
    def _from_row(row: sqlite3.Row) -> Assistant:
        avail_raw = json.loads(row["availability_json"])
        availability = tuple(
            AvailabilityBlock(
                lab_id=item["lab_id"],
                weekday=int(item["weekday"]),
                start_time=time.fromisoformat(item["start_time"]),
                end_time=time.fromisoformat(item["end_time"]),
            )
            for item in avail_raw
        )
        return Assistant(
            assistant_id=row["assistant_id"],
            student_id=row["student_id"],
            full_name=row["full_name"],
            category=AssistantCategory(row["category"]),
            weekly_hours_cap=Decimal(row["weekly_hours_cap"]),
            status=AssistantStatus(row["status"]),
            availability=availability,
            email=row["email"] if "email" in row.keys() else "",
        )

    def get_by_id(self, assistant_id: str) -> Assistant | None:
        with self._db.lock:
            row = self._db.conn.execute(
                "SELECT * FROM assistants WHERE assistant_id = ?",
                (assistant_id,),
            ).fetchone()
            return self._from_row(row) if row else None

    def list_active(self) -> list[Assistant]:
        with self._db.lock:
            rows = self._db.conn.execute(
                "SELECT * FROM assistants WHERE status = ? ORDER BY assistant_id",
                (AssistantStatus.ACTIVE.value,),
            ).fetchall()
            return [self._from_row(r) for r in rows]

    def list_all(self) -> list[Assistant]:
        with self._db.lock:
            rows = self._db.conn.execute(
                "SELECT * FROM assistants ORDER BY assistant_id"
            ).fetchall()
            return [self._from_row(r) for r in rows]

    def save(self, assistant: Assistant) -> None:
        avail_json = json.dumps(
            [
                {
                    "lab_id": b.lab_id,
                    "weekday": b.weekday,
                    "start_time": b.start_time.isoformat(timespec="minutes"),
                    "end_time": b.end_time.isoformat(timespec="minutes"),
                }
                for b in assistant.availability
            ]
        )
        with self._db.lock:
            self._db.conn.execute(
                "INSERT INTO assistants "
                "(assistant_id, student_id, full_name, category, weekly_hours_cap, status, availability_json, email) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(assistant_id) DO UPDATE SET student_id = excluded.student_id, "
                "full_name = excluded.full_name, category = excluded.category, "
                "weekly_hours_cap = excluded.weekly_hours_cap, status = excluded.status, "
                "availability_json = excluded.availability_json, email = excluded.email",
                (
                    assistant.assistant_id,
                    assistant.student_id,
                    assistant.full_name,
                    assistant.category.value,
                    str(assistant.weekly_hours_cap),
                    assistant.status.value,
                    avail_json,
                    assistant.email,
                ),
            )
            self._db.commit_if_autocommit()


class SqliteShiftRepository:
    """SQLite store for Shift entities."""

    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    @staticmethod
    def _from_row(row: sqlite3.Row) -> Shift:
        slot = TimeSlot(
            day_date=date.fromisoformat(row["day_date"]),
            start_time=time.fromisoformat(row["start_time"]),
            end_time=time.fromisoformat(row["end_time"]),
        )
        return Shift(
            shift_id=row["shift_id"],
            lab_id=row["lab_id"],
            assistant_id=row["assistant_id"],
            slot=slot,
            status=ShiftStatus(row["status"]),
            accepted_outside_availability=bool(row["accepted_outside_availability"]),
        )

    def get_by_id(self, shift_id: str) -> Shift | None:
        with self._db.lock:
            row = self._db.conn.execute(
                "SELECT * FROM shifts WHERE shift_id = ?",
                (shift_id,),
            ).fetchone()
            return self._from_row(row) if row else None

    def list_by_lab_and_date(self, lab_id: str, day_date: date) -> list[Shift]:
        with self._db.lock:
            rows = self._db.conn.execute(
                "SELECT * FROM shifts WHERE lab_id = ? AND day_date = ? ORDER BY start_time, shift_id",
                (lab_id, day_date.isoformat()),
            ).fetchall()
            return [self._from_row(r) for r in rows]

    def list_by_assistant_and_week(
        self, assistant_id: str, iso_year: int, iso_week: int
    ) -> list[Shift]:
        with self._db.lock:
            rows = self._db.conn.execute(
                "SELECT * FROM shifts WHERE assistant_id = ? ORDER BY day_date, start_time",
                (assistant_id,),
            ).fetchall()
            result: list[Shift] = []
            for r in rows:
                shift = self._from_row(r)
                if shift.slot.iso_week() == (iso_year, iso_week):
                    result.append(shift)
            return result

    def list_scheduled_ended_by(self, moment: datetime) -> list[Shift]:
        with self._db.lock:
            rows = self._db.conn.execute(
                "SELECT * FROM shifts WHERE status = ? AND day_date <= ? "
                "ORDER BY day_date, end_time, shift_id",
                (ShiftStatus.SCHEDULED.value, moment.date().isoformat()),
            ).fetchall()
        shifts = [self._from_row(r) for r in rows]
        return sorted(
            (s for s in shifts if s.slot.end_datetime() <= moment),
            key=lambda s: (s.slot.end_datetime(), s.shift_id),
        )

    def insert(self, shift: Shift) -> None:
        """Insert a new shift without overwriting an existing one."""
        with self._db.lock:
            try:
                self._db.conn.execute(
                    "INSERT INTO shifts (shift_id, lab_id, assistant_id, day_date, start_time, end_time, "
                    "status, accepted_outside_availability) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        shift.shift_id,
                        shift.lab_id,
                        shift.assistant_id,
                        shift.slot.day_date.isoformat(),
                        shift.slot.start_time.isoformat(timespec="minutes"),
                        shift.slot.end_time.isoformat(timespec="minutes"),
                        shift.status.value,
                        1 if shift.accepted_outside_availability else 0,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                msg = str(exc)
                if "UNIQUE" in msg or "PRIMARY KEY" in msg:
                    raise StateConflictError(f"Shift {shift.shift_id} already exists.") from exc
                raise InvariantViolationError(f"Shift integrity error: {msg}") from exc
            self._db.commit_if_autocommit()

    def save(self, shift: Shift) -> None:
        with self._db.lock:
            self._db.conn.execute(
                "INSERT INTO shifts (shift_id, lab_id, assistant_id, day_date, start_time, end_time, "
                "status, accepted_outside_availability) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(shift_id) DO UPDATE SET lab_id = excluded.lab_id, "
                "assistant_id = excluded.assistant_id, day_date = excluded.day_date, "
                "start_time = excluded.start_time, end_time = excluded.end_time, "
                "status = excluded.status, "
                "accepted_outside_availability = excluded.accepted_outside_availability",
                (
                    shift.shift_id,
                    shift.lab_id,
                    shift.assistant_id,
                    shift.slot.day_date.isoformat(),
                    shift.slot.start_time.isoformat(timespec="minutes"),
                    shift.slot.end_time.isoformat(timespec="minutes"),
                    shift.status.value,
                    1 if shift.accepted_outside_availability else 0,
                ),
            )
            self._db.commit_if_autocommit()


class SqliteMachineRepository:
    """SQLite store for Machine entities."""

    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    @staticmethod
    def _from_row(row: sqlite3.Row) -> Machine:
        return Machine(
            machine_id=row["machine_id"],
            lab_id=row["lab_id"],
            code=row["code"],
            status=MachineStatus(row["status"]),
        )

    def get_by_id(self, machine_id: str) -> Machine | None:
        with self._db.lock:
            row = self._db.conn.execute(
                "SELECT * FROM machines WHERE machine_id = ?",
                (machine_id,),
            ).fetchone()
            return self._from_row(row) if row else None

    def list_by_lab(self, lab_id: str) -> list[Machine]:
        with self._db.lock:
            rows = self._db.conn.execute(
                "SELECT * FROM machines WHERE lab_id = ? ORDER BY machine_id",
                (lab_id,),
            ).fetchall()
            return [self._from_row(r) for r in rows]

    def save(self, machine: Machine) -> None:
        with self._db.lock:
            self._db.conn.execute(
                "INSERT INTO machines (machine_id, lab_id, code, status) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(machine_id) DO UPDATE SET lab_id = excluded.lab_id, "
                "code = excluded.code, status = excluded.status",
                (machine.machine_id, machine.lab_id, machine.code, machine.status.value),
            )
            self._db.commit_if_autocommit()


class SqliteReservationRepository:
    """SQLite store for Reservation entities."""

    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    @staticmethod
    def _from_row(row: sqlite3.Row) -> Reservation:
        slot = TimeSlot(
            day_date=date.fromisoformat(row["day_date"]),
            start_time=time.fromisoformat(row["start_time"]),
            end_time=time.fromisoformat(row["end_time"]),
        )
        return Reservation(
            reservation_id=row["reservation_id"],
            lab_id=row["lab_id"],
            machine_id=row["machine_id"],
            student_id=row["student_id"],
            slot=slot,
            status=ReservationStatus(row["status"]),
            created_at=datetime.fromisoformat(row["created_at"]),
        )

    def get_by_id(self, reservation_id: str) -> Reservation | None:
        with self._db.lock:
            row = self._db.conn.execute(
                "SELECT * FROM reservations WHERE reservation_id = ?",
                (reservation_id,),
            ).fetchone()
            return self._from_row(row) if row else None

    def list_by_machine_and_date(self, machine_id: str, day_date: date) -> list[Reservation]:
        with self._db.lock:
            rows = self._db.conn.execute(
                "SELECT * FROM reservations WHERE machine_id = ? AND day_date = ? ORDER BY start_time",
                (machine_id, day_date.isoformat()),
            ).fetchall()
            return [self._from_row(r) for r in rows]

    def list_by_student(self, student_id: str) -> list[Reservation]:
        with self._db.lock:
            rows = self._db.conn.execute(
                "SELECT * FROM reservations WHERE student_id = ? ORDER BY day_date, start_time",
                (student_id,),
            ).fetchall()
            return [self._from_row(r) for r in rows]

    def list_active_before(self, cutoff: datetime) -> list[Reservation]:
        with self._db.lock:
            rows = self._db.conn.execute(
                "SELECT * FROM reservations WHERE status = ?",
                (ReservationStatus.ACTIVE.value,),
            ).fetchall()
            return [
                res
                for res in (self._from_row(r) for r in rows)
                if res.slot.start_datetime() < cutoff
            ]

    def list_all(self) -> list[Reservation]:
        with self._db.lock:
            rows = self._db.conn.execute(
                "SELECT * FROM reservations ORDER BY day_date, start_time, reservation_id"
            ).fetchall()
            return [self._from_row(r) for r in rows]

    def insert(self, reservation: Reservation) -> None:
        """Insert a new reservation without overwriting an existing one."""
        with self._db.lock:
            try:
                self._db.conn.execute(
                    "INSERT INTO reservations "
                    "(reservation_id, student_id, lab_id, machine_id, day_date, start_time, end_time, status, checked_in_at, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        reservation.reservation_id,
                        reservation.student_id,
                        reservation.lab_id,
                        reservation.machine_id,
                        reservation.slot.day_date.isoformat(),
                        reservation.slot.start_time.isoformat(timespec="minutes"),
                        reservation.slot.end_time.isoformat(timespec="minutes"),
                        reservation.status.value,
                        None,
                        reservation.created_at.isoformat(timespec="seconds"),
                    ),
                )
            except sqlite3.IntegrityError as exc:
                msg = str(exc)
                if "UNIQUE" in msg or "PRIMARY KEY" in msg:
                    raise StateConflictError(
                        f"Reservation {reservation.reservation_id} already exists."
                    ) from exc
                raise InvariantViolationError(f"Reservation integrity error: {msg}") from exc
            self._db.commit_if_autocommit()

    def save(self, reservation: Reservation) -> None:
        with self._db.lock:
            self._db.conn.execute(
                "INSERT INTO reservations "
                "(reservation_id, student_id, lab_id, machine_id, day_date, start_time, end_time, status, checked_in_at, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(reservation_id) DO UPDATE SET student_id = excluded.student_id, "
                "lab_id = excluded.lab_id, machine_id = excluded.machine_id, "
                "day_date = excluded.day_date, start_time = excluded.start_time, "
                "end_time = excluded.end_time, status = excluded.status, "
                "checked_in_at = excluded.checked_in_at, created_at = excluded.created_at",
                (
                    reservation.reservation_id,
                    reservation.student_id,
                    reservation.lab_id,
                    reservation.machine_id,
                    reservation.slot.day_date.isoformat(),
                    reservation.slot.start_time.isoformat(timespec="minutes"),
                    reservation.slot.end_time.isoformat(timespec="minutes"),
                    reservation.status.value,
                    None,
                    reservation.created_at.isoformat(timespec="seconds"),
                ),
            )
            self._db.commit_if_autocommit()


class SqliteAttendanceRepository:
    """SQLite store for AttendanceRecord entities."""

    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    @staticmethod
    def _from_row(row: sqlite3.Row) -> AttendanceRecord:
        return AttendanceRecord(
            record_id=row["record_id"],
            shift_id=row["shift_id"],
            assistant_id=row["assistant_id"],
            lab_id=row["lab_id"],
            check_in=datetime.fromisoformat(row["check_in"]),
            check_out=datetime.fromisoformat(row["check_out"])
            if row["check_out"]
            else None,
        )

    def get_by_id(self, record_id: str) -> AttendanceRecord | None:
        with self._db.lock:
            row = self._db.conn.execute(
                "SELECT * FROM attendance_records WHERE record_id = ?",
                (record_id,),
            ).fetchone()
            return self._from_row(row) if row else None

    def list_by_month(self, year: int, month: int) -> list[AttendanceRecord]:
        prefix = f"{year:04d}-{month:02d}-"
        with self._db.lock:
            rows = self._db.conn.execute(
                "SELECT * FROM attendance_records WHERE check_in LIKE ? ORDER BY check_in",
                (f"{prefix}%",),
            ).fetchall()
            return [self._from_row(r) for r in rows]

    def list_by_assistant(self, assistant_id: str) -> list[AttendanceRecord]:
        with self._db.lock:
            rows = self._db.conn.execute(
                "SELECT * FROM attendance_records WHERE assistant_id = ? ORDER BY check_in",
                (assistant_id,),
            ).fetchall()
            return [self._from_row(r) for r in rows]

    def insert(self, record: AttendanceRecord) -> None:
        """Insert a new attendance record without overwriting an existing one."""
        with self._db.lock:
            try:
                self._db.conn.execute(
                    "INSERT INTO attendance_records (record_id, shift_id, assistant_id, lab_id, check_in, check_out) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        record.record_id,
                        record.shift_id,
                        record.assistant_id,
                        record.lab_id,
                        record.check_in.isoformat(timespec="seconds"),
                        record.check_out.isoformat(timespec="seconds")
                        if record.check_out
                        else None,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                msg = str(exc)
                if "UNIQUE" in msg or "PRIMARY KEY" in msg:
                    raise StateConflictError(
                        f"Attendance record {record.record_id} already exists."
                    ) from exc
                raise InvariantViolationError(f"Attendance integrity error: {msg}") from exc
            self._db.commit_if_autocommit()

    def save(self, record: AttendanceRecord) -> None:
        with self._db.lock:
            self._db.conn.execute(
                "INSERT INTO attendance_records (record_id, shift_id, assistant_id, lab_id, check_in, check_out) "
                "VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(record_id) DO UPDATE SET shift_id = excluded.shift_id, "
                "assistant_id = excluded.assistant_id, lab_id = excluded.lab_id, "
                "check_in = excluded.check_in, check_out = excluded.check_out",
                (
                    record.record_id,
                    record.shift_id,
                    record.assistant_id,
                    record.lab_id,
                    record.check_in.isoformat(timespec="seconds"),
                    record.check_out.isoformat(timespec="seconds")
                    if record.check_out
                    else None,
                ),
            )
            self._db.commit_if_autocommit()


class SqliteTariffPolicyRepository:
    """SQLite store for TariffPolicy value objects."""

    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    @staticmethod
    def _from_row(row: sqlite3.Row) -> TariffPolicy:
        currency = row["currency"]
        return TariffPolicy(
            policy_id=row["policy_id"],
            effective_from=date.fromisoformat(row["effective_from"]),
            rate_cat_a=Money(Decimal(row["rate_cat_a"]), currency),
            rate_cat_b=Money(Decimal(row["rate_cat_b"]), currency),
            surcharge_percent=Decimal(row["surcharge_percent"]),
        )

    def get_effective_for(self, target_date: date) -> TariffPolicy | None:
        with self._db.lock:
            row = self._db.conn.execute(
                "SELECT * FROM tariff_policies WHERE effective_from <= ? "
                "ORDER BY effective_from DESC LIMIT 1",
                (target_date.isoformat(),),
            ).fetchone()
            return self._from_row(row) if row else None

    def save(self, policy: TariffPolicy) -> None:
        with self._db.lock:
            self._db.conn.execute(
                "INSERT INTO tariff_policies "
                "(policy_id, effective_from, rate_cat_a, rate_cat_b, currency, surcharge_percent) "
                "VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(policy_id) DO UPDATE SET effective_from = excluded.effective_from, "
                "rate_cat_a = excluded.rate_cat_a, rate_cat_b = excluded.rate_cat_b, "
                "currency = excluded.currency, surcharge_percent = excluded.surcharge_percent",
                (
                    policy.policy_id,
                    policy.effective_from.isoformat(),
                    str(policy.rate_cat_a.amount),
                    str(policy.rate_cat_b.amount),
                    policy.rate_cat_a.currency,
                    str(policy.surcharge_percent),
                ),
            )
            self._db.commit_if_autocommit()


class SqliteMonthlyClosureRepository:
    """SQLite store for immutable MonthlyClosure aggregates."""

    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    @staticmethod
    def _serialize_closure(closure: MonthlyClosure) -> str:
        policy = closure.tariff_policy
        return json.dumps(
            {
                "year": closure.year,
                "month": closure.month,
                "closed_at": closure.closed_at.isoformat(timespec="seconds"),
                "closed_by": closure.closed_by,
                "export_reference": closure.export_reference,
                "total_excess_hours": str(closure.total_excess_hours),
                "total_payout": {
                    "amount": str(closure.total_payout.amount),
                    "currency": closure.total_payout.currency,
                },
                "tariff_policy": {
                    "policy_id": policy.policy_id,
                    "effective_from": policy.effective_from.isoformat(),
                    "rate_cat_a": str(policy.rate_cat_a.amount),
                    "rate_cat_b": str(policy.rate_cat_b.amount),
                    "currency": policy.rate_cat_a.currency,
                    "surcharge_percent": str(policy.surcharge_percent),
                },
                "lines": [
                    {
                        "assistant_id": line.assistant_id,
                        "student_id": line.student_id,
                        "assistant_name": line.assistant_name,
                        "category": line.category.value,
                        "regular_hours": str(line.regular_hours),
                        "surcharge_hours": str(line.surcharge_hours),
                        "unpaid_excess_hours": str(line.unpaid_excess_hours),
                        "base_rate": {
                            "amount": str(line.base_rate.amount),
                            "currency": line.base_rate.currency,
                        },
                        "surcharge_rate": {
                            "amount": str(line.surcharge_rate.amount),
                            "currency": line.surcharge_rate.currency,
                        },
                        "total_pay": {
                            "amount": str(line.total_pay.amount),
                            "currency": line.total_pay.currency,
                        },
                    }
                    for line in closure.lines
                ],
            }
        )

    @staticmethod
    def _deserialize_closure(raw: str) -> MonthlyClosure:
        d = json.loads(raw)
        tp = d["tariff_policy"]
        policy = TariffPolicy(
            policy_id=tp["policy_id"],
            effective_from=date.fromisoformat(tp["effective_from"]),
            rate_cat_a=Money(Decimal(tp["rate_cat_a"]), tp["currency"]),
            rate_cat_b=Money(Decimal(tp["rate_cat_b"]), tp["currency"]),
            surcharge_percent=Decimal(tp["surcharge_percent"]),
        )
        lines = tuple(
            MonthlyPayrollLine(
                assistant_id=line["assistant_id"],
                assistant_name=line["assistant_name"],
                category=AssistantCategory(line["category"]),
                regular_hours=Decimal(line["regular_hours"]),
                surcharge_hours=Decimal(line["surcharge_hours"]),
                unpaid_excess_hours=Decimal(line["unpaid_excess_hours"]),
                base_rate=Money(
                    Decimal(line["base_rate"]["amount"]), line["base_rate"]["currency"]
                ),
                surcharge_rate=Money(
                    Decimal(line["surcharge_rate"]["amount"]),
                    line["surcharge_rate"]["currency"],
                ),
                total_pay=Money(
                    Decimal(line["total_pay"]["amount"]), line["total_pay"]["currency"]
                ),
                student_id=line.get("student_id", ""),
            )
            for line in d["lines"]
        )
        return MonthlyClosure(
            year=int(d["year"]),
            month=int(d["month"]),
            closed_at=datetime.fromisoformat(d["closed_at"]),
            closed_by=d["closed_by"],
            tariff_policy=policy,
            lines=lines,
            total_payout=Money(
                Decimal(d["total_payout"]["amount"]), d["total_payout"]["currency"]
            ),
            total_excess_hours=Decimal(d["total_excess_hours"]),
            export_reference=d["export_reference"],
        )

    def get_by_month(self, year: int, month: int) -> MonthlyClosure | None:
        with self._db.lock:
            row = self._db.conn.execute(
                "SELECT payload_json FROM monthly_closures WHERE year = ? AND month = ?",
                (year, month),
            ).fetchone()
            return self._deserialize_closure(row["payload_json"]) if row else None

    def save(self, closure: MonthlyClosure) -> None:
        payload = self._serialize_closure(closure)
        with self._db.lock:
            try:
                self._db.conn.execute(
                    "INSERT INTO monthly_closures (year, month, tariff_policy_id, payload_json) "
                    "VALUES (?, ?, ?, ?)",
                    (closure.year, closure.month, closure.tariff_policy.policy_id, payload),
                )
            except sqlite3.IntegrityError as exc:
                msg = str(exc)
                if "UNIQUE" in msg or "PRIMARY KEY" in msg:
                    raise MonthClosureError(
                        f"Month {closure.year:04d}-{closure.month:02d} has already been closed."
                    ) from exc
                raise InvariantViolationError(f"Monthly closure integrity error: {msg}") from exc
            self._db.commit_if_autocommit()


class SqliteNotificationAdapter:
    """SQLite-backed notification adapter so notifications persist across restarts."""

    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    def notify(self, recipient_id: str, subject: str, body: str) -> None:
        with self._db.lock:
            self._db.conn.execute(
                "INSERT INTO notifications (recipient_id, subject, body, created_at) "
                "VALUES (?, ?, ?, ?)",
                (recipient_id, subject, body, datetime.now().isoformat(timespec="seconds")),
            )
            self._db.commit_if_autocommit()

    @property
    def sent(self) -> list[SentNotification]:
        with self._db.lock:
            rows = self._db.conn.execute(
                "SELECT recipient_id, subject, body FROM notifications ORDER BY id"
            ).fetchall()
            return [
                SentNotification(
                    recipient_id=row["recipient_id"],
                    subject=row["subject"],
                    body=row["body"],
                )
                for row in rows
            ]

    def list_for_recipient(self, recipient_id: str) -> list[SentNotification]:
        with self._db.lock:
            rows = self._db.conn.execute(
                "SELECT recipient_id, subject, body FROM notifications "
                "WHERE recipient_id = ? ORDER BY id",
                (recipient_id,),
            ).fetchall()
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
        with self._db.lock:
            self._db.conn.execute("DELETE FROM notifications")
            self._db.commit_if_autocommit()
