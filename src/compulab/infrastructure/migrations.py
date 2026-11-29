"""Versioned SQL migrations for the PostgreSQL adapter.

Migrations are plain ``NNN_description.sql`` files in ``db/migrations/``. They
are applied in version order, each one inside its own transaction, and recorded
in ``schema_migrations`` together with a SHA-256 checksum. Running the runner
again is a no-op; editing a migration that was already applied is reported as
an error (write a new migration instead).

Concurrent runners (several containers starting at once) are serialized with a
PostgreSQL advisory lock, so a migration is never applied twice.

Usage::

    python -m compulab.infrastructure.migrations            # apply pending (upgrade)
    python -m compulab.infrastructure.migrations status     # list applied/pending
    python -m compulab.infrastructure.migrations --wait 60  # retry while the DB starts

The database URL comes from ``--database-url`` or ``COMPULAB_DATABASE_URL``.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import logging
import os
from pathlib import Path
import re
import sys
import time
from typing import Any

logger = logging.getLogger("compulab.migrations")

# Arbitrary, project-specific key for pg_advisory_lock (must differ from the
# key used by PostgresDatabase.init_lock()).
MIGRATION_LOCK_KEY = 74_201_001

_FILENAME_RE = re.compile(r"^(?P<version>\d{3,})_(?P<name>[a-z0-9_]+)\.sql$")

_SCHEMA_MIGRATIONS_DDL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version     TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    checksum    TEXT NOT NULL,
    applied_at  TIMESTAMPTZ NOT NULL DEFAULT now()
)
"""


class MigrationError(RuntimeError):
    """Raised when migrations are inconsistent or cannot be applied."""


@dataclass(frozen=True)
class Migration:
    """One versioned SQL migration file."""

    version: str
    name: str
    path: Path
    sql: str

    @property
    def checksum(self) -> str:
        return hashlib.sha256(self.sql.encode("utf-8")).hexdigest()


def default_migrations_dir() -> Path:
    """Return COMPULAB_MIGRATIONS_DIR or ``<repo>/db/migrations``."""
    override = os.environ.get("COMPULAB_MIGRATIONS_DIR", "").strip()
    if override:
        return Path(override)
    return Path(__file__).resolve().parents[3] / "db" / "migrations"


def discover_migrations(directory: Path | None = None) -> list[Migration]:
    """Load and validate every migration file in ``directory``, sorted by version."""
    root = directory or default_migrations_dir()
    if not root.is_dir():
        raise MigrationError(f"Migrations directory not found: {root}")
    migrations: list[Migration] = []
    seen: dict[str, Path] = {}
    for path in sorted(root.glob("*.sql")):
        match = _FILENAME_RE.match(path.name)
        if match is None:
            raise MigrationError(
                f"Invalid migration filename '{path.name}' (expected NNN_description.sql)."
            )
        version = match.group("version")
        if version in seen:
            raise MigrationError(
                f"Duplicate migration version {version}: {seen[version].name} and {path.name}."
            )
        seen[version] = path
        migrations.append(
            Migration(
                version=version,
                name=match.group("name"),
                path=path,
                sql=path.read_text(encoding="utf-8"),
            )
        )
    migrations.sort(key=lambda m: int(m.version))
    return migrations


def _psycopg() -> Any:
    try:
        import psycopg
    except ImportError as exc:  # pragma: no cover - depends on the environment
        raise MigrationError(
            "PostgreSQL support requires psycopg 3: pip install -r requirements.txt"
        ) from exc
    return psycopg


def _connect(database_url: str, connect_timeout: int = 5) -> Any:
    psycopg = _psycopg()
    return psycopg.connect(
        database_url,
        autocommit=True,
        connect_timeout=connect_timeout,
        application_name="compulab-migrations",
    )


def _applied(conn: Any) -> dict[str, str]:
    rows = conn.execute("SELECT version, checksum FROM schema_migrations").fetchall()
    return {str(version): str(checksum) for version, checksum in rows}


def _verify_applied(migrations: list[Migration], applied: dict[str, str]) -> None:
    known = {m.version: m for m in migrations}
    for version, checksum in applied.items():
        migration = known.get(version)
        if migration is None:
            raise MigrationError(
                f"Database has migration {version} applied, but no such file exists "
                "(is this image older than the database?)."
            )
        if migration.checksum != checksum:
            raise MigrationError(
                f"Migration {migration.path.name} was modified after being applied. "
                "Never edit an applied migration; add a new one instead."
            )


def apply_migrations(
    database_url: str,
    directory: Path | None = None,
    connect_timeout: int = 5,
) -> list[str]:
    """Apply every pending migration and return the versions applied (idempotent)."""
    migrations = discover_migrations(directory)
    conn = _connect(database_url, connect_timeout)
    try:
        conn.execute("SELECT pg_advisory_lock(%s)", (MIGRATION_LOCK_KEY,))
        try:
            conn.execute(_SCHEMA_MIGRATIONS_DDL)
            applied = _applied(conn)
            _verify_applied(migrations, applied)
            newly_applied: list[str] = []
            for migration in migrations:
                if migration.version in applied:
                    continue
                logger.info("Applying migration %s", migration.path.name)
                started = time.monotonic()
                with conn.transaction():
                    conn.execute(migration.sql)
                    conn.execute(
                        "INSERT INTO schema_migrations (version, name, checksum) "
                        "VALUES (%s, %s, %s)",
                        (migration.version, migration.name, migration.checksum),
                    )
                logger.info(
                    "Applied migration %s in %.0f ms",
                    migration.path.name,
                    (time.monotonic() - started) * 1000,
                )
                newly_applied.append(migration.version)
            return newly_applied
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (MIGRATION_LOCK_KEY,))
    finally:
        conn.close()


def migration_status(
    database_url: str, directory: Path | None = None
) -> list[tuple[Migration, bool]]:
    """Return (migration, is_applied) for every migration file."""
    migrations = discover_migrations(directory)
    conn = _connect(database_url)
    try:
        exists = conn.execute("SELECT to_regclass('schema_migrations') IS NOT NULL").fetchone()
        applied = _applied(conn) if exists and exists[0] else {}
    finally:
        conn.close()
    return [(m, m.version in applied) for m in migrations]


def wait_for_database(database_url: str, timeout_seconds: float) -> None:
    """Retry connecting until the database accepts connections or the timeout expires."""
    psycopg = _psycopg()
    deadline = time.monotonic() + max(timeout_seconds, 0)
    attempt = 0
    while True:
        attempt += 1
        try:
            _connect(database_url, connect_timeout=3).close()
            return
        except psycopg.OperationalError as exc:
            if time.monotonic() >= deadline:
                raise MigrationError(f"Database not reachable after {attempt} attempts: {exc}") from exc
            logger.info("Waiting for the database (attempt %d)...", attempt)
            time.sleep(min(2.0, max(deadline - time.monotonic(), 0.1)))


def main(argv: list[str] | None = None) -> int:
    """CLI entry point: ``upgrade`` (default) or ``status``."""
    parser = argparse.ArgumentParser(description="CompuLab PostgreSQL schema migrations.")
    parser.add_argument("command", nargs="?", default="upgrade", choices=("upgrade", "status"))
    parser.add_argument(
        "--database-url",
        default=os.environ.get("COMPULAB_DATABASE_URL", ""),
        help="PostgreSQL URL (default: $COMPULAB_DATABASE_URL).",
    )
    parser.add_argument(
        "--migrations-dir", type=Path, default=None, help="Directory with NNN_*.sql files."
    )
    parser.add_argument(
        "--wait",
        type=float,
        default=0.0,
        metavar="SECONDS",
        help="Keep retrying the connection for this long before giving up.",
    )
    args = parser.parse_args(argv)

    if not logging.getLogger().handlers:
        logging.basicConfig(
            level=os.environ.get("COMPULAB_LOG_LEVEL", "INFO").upper(),
            format="%(asctime)s %(levelname)s %(name)s %(message)s",
            stream=sys.stdout,
        )

    url = args.database_url.strip()
    if not url.startswith(("postgresql://", "postgres://")):
        print(
            "COMPULAB_DATABASE_URL is not a PostgreSQL URL; nothing to migrate "
            "(the SQLite adapter creates its schema on start).",
        )
        return 0

    try:
        if args.wait:
            wait_for_database(url, args.wait)
        if args.command == "status":
            for migration, is_applied in migration_status(url, args.migrations_dir):
                print(f"{'applied' if is_applied else 'pending'}  {migration.path.name}")
            return 0
        applied = apply_migrations(url, args.migrations_dir)
    except MigrationError as exc:
        print(f"Migration error: {exc}", file=sys.stderr)
        return 1
    print(f"Applied {len(applied)} migration(s)." if applied else "Database schema is up to date.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
