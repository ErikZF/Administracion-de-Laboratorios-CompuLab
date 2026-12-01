"""Integration tests for the PostgreSQL adapter and migrations.

Skipped unless ``COMPULAB_TEST_DATABASE_URL`` points to a PostgreSQL 14+ database
the tests may write to, e.g.::

    COMPULAB_TEST_DATABASE_URL=postgresql://compulab:compulab@127.0.0.1:5432/compulab_test \\
        PYTHONPATH=src python -m unittest tests.test_postgres_repos -v

Each test class works in its own throw-away schema (``compulab_test_<random>``),
dropped at the end, so the database itself is left untouched.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from decimal import Decimal
import importlib.util
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from urllib.parse import quote
import uuid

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

TEST_DATABASE_URL = os.environ.get("COMPULAB_TEST_DATABASE_URL", "").strip()
HAS_PSYCOPG = importlib.util.find_spec("psycopg") is not None
HAS_FLASK = importlib.util.find_spec("flask") is not None
REPO_ROOT = Path(__file__).resolve().parent.parent
MIGRATIONS_DIR = REPO_ROOT / "db" / "migrations"

SKIP_REASON = "Set COMPULAB_TEST_DATABASE_URL (and install psycopg) to run PostgreSQL integration tests"


def _url_with_search_path(base_url: str, schema: str) -> str:
    separator = "&" if "?" in base_url else "?"
    return f"{base_url}{separator}options={quote(f'-c search_path={schema},public')}"


@unittest.skipUnless(TEST_DATABASE_URL and HAS_PSYCOPG, SKIP_REASON)
class PostgresTestCase(unittest.TestCase):
    """Creates an isolated, migrated schema for the test class."""

    url: str
    schema: str

    @classmethod
    def setUpClass(cls) -> None:
        import psycopg

        from compulab.infrastructure.migrations import apply_migrations

        cls.schema = f"compulab_test_{uuid.uuid4().hex[:10]}"
        with psycopg.connect(TEST_DATABASE_URL, autocommit=True) as admin:
            admin.execute(f'CREATE SCHEMA "{cls.schema}"')
        cls.url = _url_with_search_path(TEST_DATABASE_URL, cls.schema)
        cls.applied = apply_migrations(cls.url, MIGRATIONS_DIR)

    @classmethod
    def tearDownClass(cls) -> None:
        import psycopg

        with psycopg.connect(TEST_DATABASE_URL, autocommit=True) as admin:
            admin.execute(f'DROP SCHEMA IF EXISTS "{cls.schema}" CASCADE')

    def setUp(self) -> None:
        from compulab.infrastructure.persistence import open_postgres_store

        self.store = open_postgres_store(self.url, auto_migrate=False)
        self.db = self.store.db
        self.db.clear_all()

    def tearDown(self) -> None:
        self.store.close()

    # -- fixtures --------------------------------------------------------------

    def _seed_basics(self) -> None:
        s = self.store
        s.lab_repo.save(Laboratory("LAB-B", "Laboratorio 2", "Campus Central Cartago", 20))
        s.lab_repo.save(Laboratory("LAB-A", "Laboratorio 1", "Campus Central Cartago", 24))
        s.coordinator_repo.save(
            Coordinator("C-SUP", "Sofía Vargas", CoordinatorRole.SUPPORT_COORDINATOR, None, "s@tec.ac.cr")
        )
        s.coordinator_repo.save(
            Coordinator("C-A", "Carlos Méndez", CoordinatorRole.LAB_COORDINATOR, "LAB-A", "c@tec.ac.cr")
        )
        s.assistant_repo.save(
            Assistant(
                "A-01",
                "202310142",
                "Diego Fernández",
                AssistantCategory.CATEGORY_A,
                Decimal("12"),
                availability=(
                    AvailabilityBlock("LAB-B", 4, time(13, 0), time(21, 0)),
                    AvailabilityBlock("LAB-A", 0, time(8, 0), time(18, 0)),
                ),
                email="d@tec.ac.cr",
            )
        )
        s.assistant_repo.save(Assistant("A-02", "202208915", "Mariana Castro", AssistantCategory.CATEGORY_B, "16"))
        s.machine_repo.save(Machine("M-A-01", "LAB-A", "A-PC01"))
        s.machine_repo.save(Machine("M-A-02", "LAB-A", "A-PC02"))


class MigrationRunnerTests(PostgresTestCase):
    def test_migrations_applied_once_and_recorded(self) -> None:
        from compulab.infrastructure.migrations import (
            apply_migrations,
            discover_migrations,
            migration_status,
        )

        expected = [m.version for m in discover_migrations(MIGRATIONS_DIR)]
        self.assertEqual(self.applied, expected)
        self.assertEqual(apply_migrations(self.url, MIGRATIONS_DIR), [])
        status = migration_status(self.url, MIGRATIONS_DIR)
        self.assertTrue(all(is_applied for _, is_applied in status))
        self.assertEqual(self.db.schema_version(), expected[-1])

    def test_edited_migration_is_detected(self) -> None:
        from compulab.infrastructure.migrations import MigrationError, apply_migrations

        with tempfile.TemporaryDirectory() as tmp:
            for path in MIGRATIONS_DIR.glob("*.sql"):
                shutil.copy(path, tmp)
            first = sorted(Path(tmp).glob("*.sql"))[0]
            first.write_text(first.read_text(encoding="utf-8") + "\n-- edited\n", encoding="utf-8")
            with self.assertRaises(MigrationError):
                apply_migrations(self.url, Path(tmp))


class RepositoryRoundTripTests(PostgresTestCase):
    def test_coordinators_and_laboratories(self) -> None:
        self._seed_basics()
        s = self.store
        # Insertion order, like SQLite rowid order.
        self.assertEqual([lab.lab_id for lab in s.lab_repo.list_all()], ["LAB-B", "LAB-A"])
        s.lab_repo.save(Laboratory("LAB-B", "Laboratorio 2 (B3-102)", "Campus Central Cartago", 22))
        lab = s.lab_repo.get_by_id("LAB-B")
        assert lab is not None
        self.assertEqual((lab.name, lab.total_machines), ("Laboratorio 2 (B3-102)", 22))
        self.assertEqual([lab.lab_id for lab in s.lab_repo.list_all()], ["LAB-B", "LAB-A"])
        self.assertIsNone(s.lab_repo.get_by_id("NOPE"))

        coord = s.coordinator_repo.get_by_id("C-A")
        assert coord is not None
        self.assertEqual(
            (coord.role, coord.assigned_lab_id, coord.email),
            (CoordinatorRole.LAB_COORDINATOR, "LAB-A", "c@tec.ac.cr"),
        )
        self.assertEqual(
            [c.coordinator_id for c in s.coordinator_repo.list_by_role(CoordinatorRole.SUPPORT_COORDINATOR)],
            ["C-SUP"],
        )
        with self.assertRaises(InvariantViolationError):  # FK to laboratories
            s.coordinator_repo.save(Coordinator("C-X", "Nadie", CoordinatorRole.LAB_COORDINATOR, "LAB-NOPE"))

    def test_assistants_keep_availability_order_and_decimal_cap(self) -> None:
        self._seed_basics()
        repo = self.store.assistant_repo
        a01 = repo.get_by_id("A-01")
        assert a01 is not None
        self.assertEqual(a01.weekly_hours_cap, Decimal("12"))
        self.assertEqual(str(a01.weekly_hours_cap), "12")
        self.assertEqual([b.lab_id for b in a01.availability], ["LAB-B", "LAB-A"])
        self.assertEqual(a01.availability[0], AvailabilityBlock("LAB-B", 4, time(13, 0), time(21, 0)))

        a01.update_weekly_cap("10.5")
        a01.resign()
        repo.save(
            Assistant(
                a01.assistant_id,
                a01.student_id,
                a01.full_name,
                a01.category,
                a01.weekly_hours_cap,
                a01.status,
                availability=(AvailabilityBlock("LAB-A", 2, time(8, 0), time(12, 0)),),
                email=a01.email,
            )
        )
        reloaded = repo.get_by_id("A-01")
        assert reloaded is not None
        self.assertEqual(reloaded.weekly_hours_cap, Decimal("10.5"))
        self.assertEqual(reloaded.status, AssistantStatus.RESIGNED)
        self.assertEqual(len(reloaded.availability), 1)
        self.assertEqual([a.assistant_id for a in repo.list_active()], ["A-02"])
        self.assertEqual([a.assistant_id for a in repo.list_all()], ["A-01", "A-02"])

    def test_shifts_by_lab_day_and_iso_week(self) -> None:
        self._seed_basics()
        repo = self.store.shift_repo
        monday = date(2026, 11, 2)  # ISO 2026-W45
        repo.save(Shift("SH-2", "LAB-A", "A-01", TimeSlot(monday, time(13, 0), time(15, 0))))
        repo.save(
            Shift(
                "SH-1",
                "LAB-A",
                "A-01",
                TimeSlot(monday, time(8, 0), time(10, 30, 45)),
                accepted_outside_availability=True,
            )
        )
        repo.save(Shift("SH-3", "LAB-B", "A-01", TimeSlot(date(2026, 11, 8), time(9, 0), time(11, 0))))
        repo.save(Shift("SH-4", "LAB-A", "A-01", TimeSlot(date(2026, 11, 9), time(9, 0), time(11, 0))))

        self.assertEqual([s.shift_id for s in repo.list_by_lab_and_date("LAB-A", monday)], ["SH-1", "SH-2"])
        week = repo.list_by_assistant_and_week("A-01", 2026, 45)
        self.assertEqual([s.shift_id for s in week], ["SH-1", "SH-2", "SH-3"])
        sh1 = repo.get_by_id("SH-1")
        assert sh1 is not None
        self.assertTrue(sh1.accepted_outside_availability)
        self.assertEqual(sh1.slot.end_time, time(10, 30))  # minute precision, like SQLite
        self.assertEqual(sh1.status, ShiftStatus.SCHEDULED)

    def test_machines_reservations_and_noshow_scan(self) -> None:
        self._seed_basics()
        s = self.store
        machine = s.machine_repo.get_by_id("M-A-01")
        assert machine is not None
        machine.mark_out_of_service()
        s.machine_repo.save(machine)
        self.assertEqual(
            [(m.machine_id, m.status) for m in s.machine_repo.list_by_lab("LAB-A")],
            [("M-A-01", MachineStatus.OUT_OF_SERVICE), ("M-A-02", MachineStatus.IN_SERVICE)],
        )

        day = date(2026, 11, 2)
        created = datetime(2026, 11, 1, 7, 45, 12, 999)
        s.reservation_repo.save(
            Reservation("R-1", "LAB-A", "M-A-02", "S1", TimeSlot(day, time(8, 0), time(10, 0)), created_at=created)
        )
        s.reservation_repo.save(
            Reservation("R-2", "LAB-A", "M-A-02", "S2", TimeSlot(day, time(10, 0), time(12, 0)), created_at=created)
        )
        r1 = s.reservation_repo.get_by_id("R-1")
        assert r1 is not None
        self.assertEqual(r1.created_at, datetime(2026, 11, 1, 7, 45, 12))
        self.assertEqual(
            [r.reservation_id for r in s.reservation_repo.list_by_machine_and_date("M-A-02", day)], ["R-1", "R-2"]
        )
        self.assertEqual([r.reservation_id for r in s.reservation_repo.list_by_student("S2")], ["R-2"])
        self.assertEqual(
            [r.reservation_id for r in s.reservation_repo.list_active_before(datetime(2026, 11, 2, 9, 0))],
            ["R-1"],
        )
        r1.check_in(datetime(2026, 11, 2, 8, 5))
        s.reservation_repo.save(r1)
        self.assertEqual(s.reservation_repo.list_active_before(datetime(2026, 11, 2, 9, 0)), [])
        self.assertEqual(
            [r.status for r in s.reservation_repo.list_all()],
            [ReservationStatus.CHECKED_IN, ReservationStatus.ACTIVE],
        )
        with self.assertRaises(InvariantViolationError):  # machine M-A-02 is not in LAB-B
            s.reservation_repo.save(
                Reservation("R-X", "LAB-B", "M-A-02", "S3", TimeSlot(day, time(14, 0), time(15, 0)), created_at=created)
            )

    def test_attendance_by_month_and_assistant(self) -> None:
        self._seed_basics()
        s = self.store
        for shift_id, day in (("SH-O", date(2026, 10, 31)), ("SH-N", date(2026, 11, 1))):
            s.shift_repo.save(
                Shift(shift_id, "LAB-A", "A-01", TimeSlot(day, time(8, 0), time(12, 0)), ShiftStatus.COMPLETED)
            )
        s.attendance_repo.save(
            AttendanceRecord(
                "ATT-1", "SH-O", "A-01", "LAB-A", datetime(2026, 10, 31, 23, 0), datetime(2026, 10, 31, 23, 59, 59)
            )
        )
        open_record = AttendanceRecord("ATT-2", "SH-N", "A-01", "LAB-A", datetime(2026, 11, 1, 0, 0))
        s.attendance_repo.save(open_record)
        self.assertEqual([r.record_id for r in s.attendance_repo.list_by_month(2026, 10)], ["ATT-1"])
        self.assertEqual([r.record_id for r in s.attendance_repo.list_by_month(2026, 11)], ["ATT-2"])
        self.assertEqual([r.record_id for r in s.attendance_repo.list_by_month(2026, 12)], [])

        open_record.close_attendance(datetime(2026, 11, 1, 1, 30))
        s.attendance_repo.save(open_record)
        reloaded = s.attendance_repo.get_by_id("ATT-2")
        assert reloaded is not None
        self.assertEqual(reloaded.worked_hours(), Decimal("1.5"))
        self.assertEqual([r.record_id for r in s.attendance_repo.list_by_assistant("A-01")], ["ATT-1", "ATT-2"])

    def test_tariff_policy_effective_date(self) -> None:
        repo = self.store.tariff_policy_repo
        repo.save(TariffPolicy("TP-1", date(2026, 1, 1), Money("2000"), Money("2500"), Decimal("20")))
        repo.save(TariffPolicy("TP-2", date(2026, 7, 1), Money("2200"), Money("2750"), Decimal("25")))
        self.assertIsNone(repo.get_effective_for(date(2025, 12, 31)))
        policy = repo.get_effective_for(date(2026, 10, 15))
        assert policy is not None
        self.assertEqual(policy.policy_id, "TP-2")
        self.assertEqual(policy.rate_cat_b, Money("2750", "CRC"))
        self.assertEqual(policy.surcharge_percent, Decimal("25"))

    def test_students_credentials_and_meta(self) -> None:
        self.db.save_students((StudentProfile("202401001", "Esteban", "e@estudiantec.cr", True),))
        self.assertEqual(self.db.load_students()[0].email, "e@estudiantec.cr")
        self.db.save_credentials({"202401001": "hash-1"})
        self.db.save_credentials({"202401001": "hash-2"})
        self.assertEqual(self.db.get_password_hash("202401001"), "hash-2")
        self.assertIsNone(self.db.get_password_hash("nobody"))
        self.db.set_meta("known", [[2026, 10]])
        self.assertEqual(self.db.get_meta("known"), [[2026, 10]])
        self.assertEqual(self.db.get_meta("missing", "default"), "default")
        self.assertEqual(self.db.get_meta_many(["known", "missing"]), {"known": [[2026, 10]]})

    def test_notifications_and_strict_insert_duplicate_rejection(self) -> None:
        self._seed_basics()
        s = self.store
        s.notifications.notify("U-1", "Asunto 1", "Cuerpo 1")
        s.notifications.notify("U-2", "Asunto 2", "Cuerpo 2")
        self.assertEqual(len(s.notifications.sent), 2)
        self.assertEqual(
            [n.subject for n in s.notifications.list_for_recipient("U-1")],
            ["Asunto 1"],
        )

        day = date(2026, 11, 2)
        shift = Shift("SH-INS-1", "LAB-A", "A-01", TimeSlot(day, time(8, 0), time(10, 0)))
        s.shift_repo.insert(shift)
        with self.assertRaises(StateConflictError):
            s.shift_repo.insert(shift)

        res = Reservation(
            "RES-INS-1",
            "LAB-A",
            "M-A-01",
            "S1",
            TimeSlot(day, time(8, 0), time(10, 0)),
            created_at=datetime(2026, 11, 1, 8, 0),
        )
        s.reservation_repo.insert(res)
        with self.assertRaises(StateConflictError):
            s.reservation_repo.insert(res)

        att = AttendanceRecord("AR-INS-1", "SH-INS-1", "A-01", "LAB-A", datetime(2026, 11, 2, 8, 0))
        s.attendance_repo.insert(att)
        with self.assertRaises(StateConflictError):
            s.attendance_repo.insert(att)


class IntegrityConstraintTests(PostgresTestCase):
    def test_overlapping_shifts_for_one_assistant_are_rejected_across_labs(self) -> None:
        self._seed_basics()
        repo = self.store.shift_repo
        day = date(2026, 11, 2)
        repo.save(Shift("SH-1", "LAB-A", "A-01", TimeSlot(day, time(8, 0), time(12, 0))))
        with self.assertRaises(OverlapError):
            repo.save(Shift("SH-2", "LAB-B", "A-01", TimeSlot(day, time(11, 0), time(13, 0))))
        # Contiguous ('[)' range), another assistant, or a non-SCHEDULED shift is fine.
        repo.save(Shift("SH-3", "LAB-B", "A-01", TimeSlot(day, time(12, 0), time(14, 0))))
        repo.save(Shift("SH-4", "LAB-B", "A-02", TimeSlot(day, time(8, 0), time(12, 0))))
        repo.save(Shift("SH-5", "LAB-B", "A-01", TimeSlot(day, time(9, 0), time(10, 0)), ShiftStatus.UNCOVERED))
        self.assertIsNone(repo.get_by_id("SH-2"))

    def test_machine_overlap_and_one_active_reservation_per_student(self) -> None:
        self._seed_basics()
        repo = self.store.reservation_repo
        day = date(2026, 11, 2)
        now = datetime(2026, 11, 1, 8, 0)
        repo.save(Reservation("R-1", "LAB-A", "M-A-01", "S1", TimeSlot(day, time(8, 0), time(10, 0)), created_at=now))
        with self.assertRaises(OverlapError):
            repo.save(
                Reservation("R-2", "LAB-A", "M-A-01", "S2", TimeSlot(day, time(9, 0), time(11, 0)), created_at=now)
            )
        with self.assertRaises(ReservationLimitError):
            repo.save(
                Reservation("R-3", "LAB-A", "M-A-02", "S1", TimeSlot(day, time(14, 0), time(15, 0)), created_at=now)
            )
        # Once released, the slot and the student's quota are free again.
        released = repo.get_by_id("R-1")
        assert released is not None
        released.release_no_show(datetime(2026, 11, 2, 8, 20))
        repo.save(released)
        repo.save(Reservation("R-2", "LAB-A", "M-A-01", "S2", TimeSlot(day, time(9, 0), time(11, 0)), created_at=now))
        repo.save(Reservation("R-3", "LAB-A", "M-A-02", "S1", TimeSlot(day, time(14, 0), time(15, 0)), created_at=now))

    def test_closed_month_is_immutable(self) -> None:
        import psycopg

        self._seed_basics()
        s = self.store
        oct_day = date(2026, 10, 5)
        s.shift_repo.save(
            Shift("SH-O", "LAB-A", "A-01", TimeSlot(oct_day, time(18, 0), time(21, 0)), ShiftStatus.COMPLETED)
        )
        record = AttendanceRecord(
            "ATT-1", "SH-O", "A-01", "LAB-A", datetime(2026, 10, 5, 18, 0), datetime(2026, 10, 5, 21, 0)
        )
        s.attendance_repo.save(record)
        policy = TariffPolicy("TP-2", date(2026, 7, 1), Money("2200"), Money("2750"), Decimal("25"))
        s.tariff_policy_repo.save(policy)
        line = MonthlyPayrollLine(
            "A-01",
            "Diego Fernández",
            AssistantCategory.CATEGORY_A,
            Decimal("0"),
            Decimal("3"),
            Decimal("0.3333333333333333333333333333"),
            Money("2200"),
            Money("2750"),
            Money("8250"),
            student_id="202310142",
        )
        closure = MonthlyClosure(
            2026,
            10,
            datetime(2026, 11, 1, 8, 30, 15),
            "C-SUP",
            policy,
            (line,),
            Money("8250"),
            Decimal("0.3333333333333333333333333333"),
            "BECAS-2026-10",
        )
        s.closure_repo.save(closure)

        loaded = s.closure_repo.get_by_month(2026, 10)
        assert loaded is not None
        self.assertIsNone(s.closure_repo.get_by_month(2026, 9))
        self.assertEqual(loaded.total_payout, Money("8250"))
        self.assertEqual(loaded.total_excess_hours, Decimal("0.3333333333333333333333333333"))
        self.assertEqual(loaded.tariff_policy.policy_id, "TP-2")
        self.assertEqual(loaded.lines[0].surcharge_hours, Decimal("3"))
        self.assertEqual(loaded.lines[0].student_id, "202310142")
        self.assertEqual(loaded.closed_at, datetime(2026, 11, 1, 8, 30, 15))
        self.assertEqual(loaded.export_reference, "BECAS-2026-10")

        with self.assertRaises(MonthClosureError):  # cannot be saved/recomputed twice
            s.closure_repo.save(closure)
        record_edit = AttendanceRecord(
            "ATT-1", "SH-O", "A-01", "LAB-A", datetime(2026, 10, 5, 18, 0), datetime(2026, 10, 5, 22, 0)
        )
        with self.assertRaises(MonthClosureError):
            s.attendance_repo.save(record_edit)
        with self.assertRaises(MonthClosureError):
            s.attendance_repo.save(
                AttendanceRecord(
                    "ATT-2", "SH-O", "A-01", "LAB-A", datetime(2026, 10, 6, 8, 0), datetime(2026, 10, 6, 9, 0)
                )
            )
        with self.assertRaises(MonthClosureError):
            s.shift_repo.save(Shift("SH-O2", "LAB-A", "A-01", TimeSlot(date(2026, 10, 30), time(8, 0), time(9, 0))))
        for statement in (
            "UPDATE monthly_closures SET total_payout = 0",
            "DELETE FROM monthly_closures",
            "UPDATE payroll_lines SET total_pay = 0",
            "DELETE FROM attendance_records",
        ):
            with self.subTest(statement=statement):
                # Through the adapter: translated to the domain error...
                with self.assertRaises(MonthClosureError):
                    self.db.execute(statement)
                # ...and enforced by the engine for any other client too.
                with psycopg.connect(self.url, autocommit=True) as raw:
                    with self.assertRaises(psycopg.Error) as ctx:
                        raw.execute(statement)
                    self.assertEqual(ctx.exception.sqlstate, "SG001")
        # The following month stays writable.
        s.shift_repo.save(Shift("SH-N", "LAB-A", "A-01", TimeSlot(date(2026, 11, 2), time(8, 0), time(9, 0))))
        # The demo reset (TRUNCATE) still works.
        self.db.clear_all()
        self.assertIsNone(s.closure_repo.get_by_month(2026, 10))


class OperationalTests(PostgresTestCase):
    def test_clock_is_shared_between_processes(self) -> None:
        from compulab.infrastructure.persistence import open_postgres_store
        from compulab.infrastructure.postgres_repos import PostgresClock

        start = datetime(2026, 11, 1, 8, 30)
        clock_a = PostgresClock(self.db, start)
        other = open_postgres_store(self.url, auto_migrate=False)
        try:
            clock_b = PostgresClock(other.db, datetime(2030, 1, 1))  # does not overwrite
            self.assertEqual(clock_b.now(), start)
            self.assertEqual(clock_a.advance(timedelta(minutes=45)), datetime(2026, 11, 1, 9, 15))
            self.assertEqual(clock_b.now(), datetime(2026, 11, 1, 9, 15))
            clock_b.set_time(datetime(2026, 12, 1, 7, 0))
            self.assertEqual(clock_a.now(), datetime(2026, 12, 1, 7, 0))
        finally:
            other.close()

    def test_reconnects_after_the_connection_is_killed(self) -> None:
        import psycopg

        self._seed_basics()
        pid = self.db.fetchone("SELECT pg_backend_pid() AS pid")["pid"]
        with psycopg.connect(TEST_DATABASE_URL, autocommit=True) as admin:
            admin.execute("SELECT pg_terminate_backend(%s)", (pid,))
        self.assertEqual(len(self.store.lab_repo.list_all()), 2)
        self.assertNotEqual(self.db.fetchone("SELECT pg_backend_pid() AS pid")["pid"], pid)
        self.db.ping()


@unittest.skipUnless(HAS_FLASK, "Flask not installed")
class WebOnPostgresTests(PostgresTestCase):
    """The whole API on PostgreSQL behaves exactly like on SQLite."""

    def _apps(self):  # type: ignore[no-untyped-def]
        from compulab.web.app import create_app
        from compulab.web.config import Settings

        pg_app = create_app(settings=Settings(database_url=self.url, auto_migrate=False))
        sqlite_app = create_app(db_path=":memory:")
        self.addCleanup(pg_app.config["COMPULAB_RUNTIME"].store.close)
        return pg_app.test_client(), sqlite_app.test_client()

    def _auth(self, client, identifier: str) -> dict[str, str]:  # type: ignore[no-untyped-def]
        resp = client.post("/api/auth/login", json={"identifier": identifier, "password": "compulab123"})
        self.assertEqual(resp.status_code, 200)
        return {"Authorization": f"Bearer {resp.get_json()['token']}"}

    def _same(  # type: ignore[no-untyped-def]
        self, pg, lite, method: str, path: str, body: dict | None = None, *, actor: str | None = None
    ) -> dict:
        pg_headers = self._auth(pg, actor) if actor else {}
        lite_headers = self._auth(lite, actor) if actor else {}
        if body is not None:
            pg_resp = getattr(pg, method)(path, json=body, headers=pg_headers)
            lite_resp = getattr(lite, method)(path, json=body, headers=lite_headers)
        else:
            pg_resp = getattr(pg, method)(path, headers=pg_headers)
            lite_resp = getattr(lite, method)(path, headers=lite_headers)
        self.assertEqual(pg_resp.status_code, lite_resp.status_code, path)
        self.assertEqual(pg_resp.get_json(), lite_resp.get_json(), path)
        return pg_resp.get_json()

    def test_api_parity_with_sqlite(self) -> None:
        pg, lite = self._apps()
        state = self._same(pg, lite, "get", "/api/state")
        self.assertEqual(state["metrics"]["total_machines"], 94)
        self._same(
            pg,
            lite,
            "post",
            "/api/shifts/assign",
            {
                "shift_id": "SH-PARITY-1",
                "coordinator_id": "C-C1",
                "lab_id": "LAB-C1",
                "assistant_id": "A-01",
                "day_date": "2026-11-02",
                "start_time": "13:00",
                "end_time": "15:00",
            },
            actor="C-C1",
        )
        # Outside availability, accepted by the assistant: the flag must survive the
        # round trip on both backends (SQLite used to drop it).
        override = self._same(
            pg,
            lite,
            "post",
            "/api/shifts/assign",
            {
                "shift_id": "SH-PARITY-2",
                "coordinator_id": "C-C2",
                "lab_id": "LAB-C2",
                "assistant_id": "A-02",
                "day_date": "2026-11-03",
                "start_time": "08:00",
                "end_time": "12:00",
                "assistant_accepted_override": True,
            },
            actor="C-C2",
        )
        self.assertTrue(override["shift"]["accepted_outside_availability"])
        reloaded = self._same(pg, lite, "get", "/api/state")
        self.assertTrue(
            next(s for s in reloaded["shifts"] if s["shift_id"] == override["shift"]["shift_id"])[
                "accepted_outside_availability"
            ]
        )
        self._same(
            pg,
            lite,
            "post",
            "/api/reservations",
            {
                "reservation_id": "RES-PARITY-1",
                "lab_id": "LAB-C1",
                "machine_id": "M-C1-02",
                "student_id": "202401001",
                "day_date": "2026-11-01",
                "start_time": "09:00",
                "end_time": "11:00",
            },
            actor="202401001",
        )
        self._same(pg, lite, "post", "/api/reservations/release-noshows", {})
        self._same(
            pg,
            lite,
            "post",
            "/api/machines/toggle-status",
            {"machine_id": "M-C1-03", "actor_id": "A-01"},
            actor="A-01",
        )
        self._same(
            pg,
            lite,
            "post",
            "/api/payroll/close",
            {"year": 2026, "month": 10, "coordinator_id": "C-SUP"},
            actor="C-SUP",
        )
        again = self._same(
            pg,
            lite,
            "post",
            "/api/payroll/close",
            {"year": 2026, "month": 10, "coordinator_id": "C-SUP"},
            actor="C-SUP",
        )
        self.assertEqual(again["code"], "MONTH_CLOSURE_ERROR")
        self._same(pg, lite, "post", "/api/clock/advance", {"hours": 2})
        self._same(pg, lite, "get", "/api/state", actor="C-SUP")
        self._same(pg, lite, "get", "/api/payroll/export?year=2026&month=10", actor="C-SUP")
        # 12:30: the morning shifts nobody checked in become UNCOVERED on both backends.
        self._same(pg, lite, "post", "/api/clock/advance", {"hours": 2})
        after_noon = self._same(pg, lite, "get", "/api/state", actor="C-SUP")
        self.assertEqual(next(s for s in after_noon["shifts"] if s["shift_id"] == "SH-101")["status"], "UNCOVERED")
        pg_login = pg.post("/api/auth/login", json={"identifier": "C-SUP", "password": "compulab123"})
        lite_login = lite.post("/api/auth/login", json={"identifier": "C-SUP", "password": "compulab123"})
        self.assertEqual(pg_login.status_code, 200)
        self.assertEqual(lite_login.status_code, 200)
        self.assertTrue(pg_login.get_json().get("token"))
        self.assertTrue(lite_login.get_json().get("token"))
        self._same(pg, lite, "post", "/api/reset", {})
        self._same(pg, lite, "get", "/api/state")

    def test_readiness_reports_postgres_schema_version(self) -> None:
        pg, _ = self._apps()
        ready = pg.get("/api/health/ready")
        self.assertEqual(ready.status_code, 200)
        database = ready.get_json()["checks"]["database"]
        self.assertEqual(database["backend"], "postgresql")
        self.assertEqual(database["schema_version"], self.applied[-1])

    def test_workers_share_state_through_the_database(self) -> None:
        from compulab.web.app import create_app
        from compulab.web.config import Settings

        settings = Settings(database_url=self.url, auto_migrate=False)
        worker_a = create_app(settings=settings)
        worker_b = create_app(settings=settings)  # finds the data seeded by worker A
        self.addCleanup(worker_a.config["COMPULAB_RUNTIME"].store.close)
        self.addCleanup(worker_b.config["COMPULAB_RUNTIME"].store.close)
        a, b = worker_a.test_client(), worker_b.test_client()
        sup_a = self._auth(a, "C-SUP")
        sup_b = self._auth(b, "C-SUP")

        self.assertEqual(
            a.post(
                "/api/payroll/close",
                json={"year": 2026, "month": 10, "coordinator_id": "C-SUP"},
                headers=sup_a,
            ).status_code,
            200,
        )
        self.assertEqual(a.post("/api/clock/advance", json={"minutes": 30}).status_code, 200)
        state_b = b.get("/api/state", headers=sup_b).get_json()
        self.assertEqual(state_b["clock"], "2026-11-01T09:00:00")
        self.assertEqual([c["period"] for c in state_b["closures"]], ["2026-10"])
        self.assertGreaterEqual(len(state_b["notifications"]), 1)
        conflict = b.post(
            "/api/payroll/close",
            json={"year": 2026, "month": 10, "coordinator_id": "C-SUP"},
            headers=sup_b,
        )
        self.assertEqual(conflict.status_code, 409)
        # Worker B never saw the export: it regenerates the CSV from the stored closure.
        csv_resp = b.get("/api/payroll/export?year=2026&month=10", headers=sup_b)
        self.assertEqual(csv_resp.status_code, 200)
        self.assertEqual(
            csv_resp.get_data(as_text=True),
            a.get("/api/payroll/export?year=2026&month=10", headers=sup_a).get_data(as_text=True),
        )
        self.assertIn("TOTAL", csv_resp.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
