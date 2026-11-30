"""Platform tests: configuration, health endpoints, security headers, migrations layout.

They run on SQLite (in memory) and need no external service.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
import tempfile
import unittest

from compulab import __version__
from compulab.infrastructure.migrations import MigrationError, discover_migrations
from compulab.infrastructure.persistence import is_postgres_url, redact_url

HAS_FLASK = importlib.util.find_spec("flask") is not None

if HAS_FLASK:
    from compulab.web.app import create_app
    from compulab.web.config import ConfigError, Settings

REPO_ROOT = Path(__file__).resolve().parent.parent


class VersionTests(unittest.TestCase):
    def test_version_is_semver(self) -> None:
        parts = __version__.split(".")
        self.assertEqual(len(parts), 3)
        self.assertTrue(all(p.isdigit() for p in parts))


class PersistenceHelpersTests(unittest.TestCase):
    def test_postgres_url_detection(self) -> None:
        self.assertTrue(is_postgres_url("postgresql://u:p@db:5432/compulab"))
        self.assertTrue(is_postgres_url("postgres://u@db/compulab"))
        self.assertFalse(is_postgres_url(None))
        self.assertFalse(is_postgres_url(""))
        self.assertFalse(is_postgres_url("sqlite:///data/compulab.db"))

    def test_redact_url_hides_password(self) -> None:
        self.assertEqual(
            redact_url("postgresql://compulab:s3cr3t@db:5432/compulab"),
            "postgresql://compulab:***@db:5432/compulab",
        )
        self.assertEqual(redact_url("postgresql://compulab@db/compulab"), "postgresql://compulab@db/compulab")


class MigrationFilesTests(unittest.TestCase):
    def test_repository_migrations_are_well_formed(self) -> None:
        migrations = discover_migrations(REPO_ROOT / "db" / "migrations")
        self.assertGreaterEqual(len(migrations), 4)
        versions = [m.version for m in migrations]
        self.assertEqual(versions, sorted(versions, key=int))
        self.assertEqual(migrations[0].version, "001")
        for migration in migrations:
            self.assertTrue(migration.sql.strip())
            self.assertEqual(len(migration.checksum), 64)

    def test_invalid_and_duplicate_filenames_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "001_init.sql").write_text("SELECT 1;", encoding="utf-8")
            (root / "001_other.sql").write_text("SELECT 1;", encoding="utf-8")
            with self.assertRaises(MigrationError):
                discover_migrations(root)
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "init.sql").write_text("SELECT 1;", encoding="utf-8")
            with self.assertRaises(MigrationError):
                discover_migrations(Path(tmp))


@unittest.skipUnless(HAS_FLASK, "Flask not installed")
class SettingsTests(unittest.TestCase):
    def test_defaults_without_environment(self) -> None:
        settings = Settings.from_env({})
        self.assertEqual(settings.env, "development")
        self.assertEqual(settings.backend, "sqlite")
        self.assertTrue(settings.seed)
        self.assertTrue(settings.use_real_clock)
        self.assertTrue(settings.demo_endpoints)
        self.assertFalse(settings.demo_staff)
        self.assertEqual(settings.log_format, "text")
        self.assertIn("http://localhost:5173", settings.cors_origins)

    def test_production_defaults_disable_demo_endpoints_and_demo_staff(self) -> None:
        settings = Settings.from_env({"COMPULAB_ENV": "production"})
        self.assertTrue(settings.is_production)
        self.assertFalse(settings.demo_endpoints)
        self.assertFalse(settings.demo_staff)
        self.assertNotIn("secret_key", settings.describe())

    def test_production_postgres_configuration(self) -> None:
        settings = Settings.from_env(
            {
                "COMPULAB_ENV": "production",
                "COMPULAB_DATABASE_URL": "postgresql://compulab:pw@db:5432/compulab",
                "COMPULAB_SEED": "false",
                "COMPULAB_CLOCK": "demo",
                "COMPULAB_CORS_ORIGINS": "https://compulab.tec.ac.cr/, https://otro.tec.ac.cr",
                "COMPULAB_DB_STATEMENT_TIMEOUT_MS": "2000",
                "COMPULAB_LOG_LEVEL": "warning",
            }
        )
        self.assertTrue(settings.is_production)
        self.assertEqual(settings.backend, "postgresql")
        self.assertFalse(settings.seed)
        self.assertFalse(settings.use_real_clock)
        self.assertFalse(settings.demo_endpoints)
        self.assertFalse(settings.demo_staff)
        self.assertEqual(settings.log_format, "json")
        self.assertEqual(settings.log_level, "WARNING")
        self.assertEqual(settings.cors_origins, ("https://compulab.tec.ac.cr", "https://otro.tec.ac.cr"))
        self.assertEqual(settings.store_options()["statement_timeout_ms"], 2000)
        self.assertNotIn("pw", str(settings.describe()))

    def test_invalid_values_fail_fast(self) -> None:
        for env in (
            {"COMPULAB_ENV": "staging"},
            {"COMPULAB_SEED": "maybe"},
            {"COMPULAB_CLOCK": "fast"},
            {"COMPULAB_DB_CONNECT_TIMEOUT": "abc"},
            {"COMPULAB_DB_CONNECT_TIMEOUT": "0"},
            {"COMPULAB_LOG_FORMAT": "xml"},
        ):
            with self.subTest(env=env), self.assertRaises(ConfigError):
                Settings.from_env(env)


@unittest.skipUnless(HAS_FLASK, "Flask not installed")
class HealthAndHeadersTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = create_app(db_path=":memory:")
        self.addCleanup(self.app.config["COMPULAB_RUNTIME"].store.close)
        self.client = self.app.test_client()

    def test_liveness(self) -> None:
        resp = self.client.get("/api/health")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers.get("Cache-Control"), "no-store")
        data = resp.get_json()
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["version"], __version__)
        self.assertEqual(data["environment"], "development")

    def test_readiness_ok_and_failure(self) -> None:
        ok = self.client.get("/api/health/ready")
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.headers.get("Cache-Control"), "no-store")
        self.assertEqual(ok.get_json()["status"], "ready")
        self.assertEqual(ok.get_json()["checks"]["database"]["backend"], "sqlite")

        db = self.app.config["COMPULAB_RUNTIME"].container.db

        def broken_ping() -> None:
            raise RuntimeError("database down")

        db.ping = broken_ping  # type: ignore[method-assign]
        down = self.client.get("/api/health/ready")
        self.assertEqual(down.status_code, 503)
        body = down.get_json()
        self.assertEqual(body["status"], "unavailable")
        self.assertEqual(body["checks"]["database"]["status"], "error")
        self.assertNotIn("database down", str(body))
        # Liveness must not depend on the database.
        self.assertEqual(self.client.get("/api/health").status_code, 200)

    def test_basic_security_headers_and_request_id(self) -> None:
        resp = self.client.get("/api/state", headers={"X-Request-ID": "abc-123"})
        self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(resp.headers.get("X-Frame-Options"), "DENY")
        self.assertEqual(resp.headers.get("Referrer-Policy"), "strict-origin-when-cross-origin")
        self.assertEqual(resp.headers.get("X-Request-ID"), "abc-123")
        self.assertIsNone(resp.headers.get("Content-Security-Policy"))
        generated = self.client.get("/api/state", headers={"X-Request-ID": "bad id <script>"})
        self.assertRegex(generated.headers.get("X-Request-ID", ""), r"^[0-9a-f]{32}$")

    def test_clock_can_be_set_to_exact_datetime(self) -> None:
        resp = self.client.post("/api/clock/advance", json={"iso_datetime": "2026-11-02T09:00"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json()["clock"], "2026-11-02T09:00:00")
        self.assertEqual(self.client.get("/api/state").get_json()["clock"], "2026-11-02T09:00:00")

    def test_oversized_body_returns_json_413(self) -> None:
        resp = self.client.post(
            "/api/auth/login",
            data=b"{" + b" " * (1024 * 1024 + 10) + b"}",
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 413)
        self.assertEqual(resp.get_json()["code"], "INVALID_REQUEST")


@unittest.skipUnless(HAS_FLASK, "Flask not installed")
class ProductionModeTests(unittest.TestCase):
    def test_production_csp_cors_and_demo_endpoint_gate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dist = Path(tmp)
            (dist / "index.html").write_text(
                "<html><head><script>window.theme='light';</script>"
                "<script type=\"module\" src=\"/assets/app.js\"></script></head></html>",
                encoding="utf-8",
            )
            settings = Settings(
                env="production",
                sqlite_path=":memory:",
                use_real_clock=False,
                demo_endpoints=False,
                cors_origins=("https://compulab.tec.ac.cr",),
            )
            app = create_app(frontend_dir=dist, settings=settings)
            client = app.test_client()

            with client.get("/") as page:
                csp = page.headers.get("Content-Security-Policy", "")
                self.assertIn("default-src 'self'", csp)
                self.assertIn("frame-ancestors 'none'", csp)
                # Hash of the inline bootstrap script, so it runs without 'unsafe-inline'.
                self.assertIn("'sha256-", csp)
                self.assertNotIn("'unsafe-inline' 'sha256", csp)
                # Only same-origin resources: no external hosts (no Google Fonts) and no
                # 'unsafe-inline' anywhere.
                self.assertNotIn("http", csp)
                self.assertNotIn("googleapis", csp)
                self.assertNotIn("gstatic", csp)
                self.assertNotIn("'unsafe-inline'", csp)
                self.assertIn("style-src 'self';", csp)
                self.assertIn("font-src 'self';", csp)

            allowed = client.get("/api/health", headers={"Origin": "https://compulab.tec.ac.cr"})
            self.assertEqual(
                allowed.headers.get("Access-Control-Allow-Origin"), "https://compulab.tec.ac.cr"
            )
            vite = client.get("/api/health", headers={"Origin": "http://localhost:5173"})
            self.assertIsNone(vite.headers.get("Access-Control-Allow-Origin"))

            for path in ("/api/reset", "/api/clock/advance"):
                blocked = client.post(path, json={"minutes": 5})
                self.assertEqual(blocked.status_code, 404, path)
                self.assertEqual(blocked.get_json()["code"], "NOT_FOUND")

    def test_real_clock_rejects_clock_advance(self) -> None:
        app = create_app(settings=Settings(sqlite_path=":memory:", use_real_clock=True))
        client = app.test_client()
        for body in ({"minutes": 5}, {"iso_datetime": "2026-11-02T09:00"}):
            resp = client.post("/api/clock/advance", json=body)
            self.assertEqual(resp.status_code, 409, body)
            self.assertEqual(resp.get_json()["code"], "CLOCK_NOT_SIMULATED")
        # Malformed bodies are still reported as such.
        bad = client.post("/api/clock/advance", data="{", content_type="application/json")
        self.assertEqual(bad.status_code, 400)


class SqliteStoreIntegrityTests(unittest.TestCase):
    """Verify SQLite UoW transactions, FKs, strict insert(), notifications, and student_id."""

    def test_uow_transaction_insert_fks_notifications_and_payroll_student_id(self) -> None:
        from datetime import date, datetime, time
        from decimal import Decimal

        from compulab.domain.entities import (
            Assistant,
            AttendanceRecord,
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
        from compulab.domain.value_objects import (
            AssistantCategory,
            Money,
            TariffPolicy,
            TimeSlot,
        )
        from compulab.infrastructure.persistence import open_sqlite_store

        store = open_sqlite_store(":memory:")
        self.addCleanup(store.close)

        store.lab_repo.save(Laboratory("LAB-1", "Lab 1", "Cartago", 10))
        store.assistant_repo.save(
            Assistant("A-1", "2024001", "Ana", AssistantCategory.CATEGORY_A, Decimal("12"))
        )
        store.machine_repo.save(Machine("M-1", "LAB-1", "PC01"))

        # Strict insert rejects duplicate PKs and enforces FKs
        sh = Shift("SH-1", "LAB-1", "A-1", TimeSlot(date(2026, 11, 2), time(8, 0), time(12, 0)))
        store.shift_repo.insert(sh)
        with self.assertRaises(StateConflictError):
            store.shift_repo.insert(sh)
        with self.assertRaises(InvariantViolationError):
            store.shift_repo.insert(
                Shift("SH-BAD", "LAB-NOPE", "A-1", TimeSlot(date(2026, 11, 2), time(13, 0), time(15, 0)))
            )

        res = Reservation(
            "RES-1",
            "LAB-1",
            "M-1",
            "202401001",
            TimeSlot(date(2026, 11, 2), time(8, 0), time(10, 0)),
            created_at=datetime(2026, 11, 1, 8, 0),
        )
        store.reservation_repo.insert(res)
        with self.assertRaises(StateConflictError):
            store.reservation_repo.insert(res)

        att = AttendanceRecord("AR-1", "SH-1", "A-1", "LAB-1", datetime(2026, 11, 2, 8, 0))
        store.attendance_repo.insert(att)
        with self.assertRaises(StateConflictError):
            store.attendance_repo.insert(att)

        # MonthlyClosure persists student_id and rejects duplicate saves
        policy = TariffPolicy("TP-1", date(2026, 1, 1), Money("2200"), Money("2750"), Decimal("25"))
        store.tariff_policy_repo.save(policy)
        line = MonthlyPayrollLine(
            "A-1",
            "Ana",
            AssistantCategory.CATEGORY_A,
            Decimal("4"),
            Decimal("0"),
            Decimal("0"),
            Money("2200"),
            Money("2750"),
            Money("8800"),
            student_id="2024001",
        )
        closure = MonthlyClosure(
            2026,
            10,
            datetime(2026, 11, 1, 9, 0),
            "C-SUP",
            policy,
            (line,),
            Money("8800"),
            Decimal("0"),
            "BECAS-2026-10",
        )
        store.closure_repo.save(closure)
        reloaded = store.closure_repo.get_by_month(2026, 10)
        self.assertIsNotNone(reloaded)
        assert reloaded is not None
        self.assertEqual(reloaded.lines[0].student_id, "2024001")
        with self.assertRaises(MonthClosureError):
            store.closure_repo.save(closure)

        # Persistent notifications + UoW rollback
        store.notifications.notify("U-1", "S1", "B1")
        store.notifications.notify("U-2", "S2", "B2")
        self.assertEqual(len(store.notifications.list_for_recipient("U-1")), 1)
        with self.assertRaises(RuntimeError):
            with store.db.transaction():
                store.notifications.notify("U-3", "S3", "B3")
                raise RuntimeError("force rollback")
        self.assertEqual(len(store.notifications.sent), 2)

        # clear_all respects FK order
        store.db.clear_all()
        self.assertEqual(store.lab_repo.list_all(), [])
        self.assertEqual(store.notifications.sent, [])


if __name__ == "__main__":
    unittest.main()
