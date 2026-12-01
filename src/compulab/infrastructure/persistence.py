"""Persistence backend selection: one factory for the SQLite and PostgreSQL adapters.

``open_store()`` returns a :class:`PersistenceStore` bundling the database
handle, every repository and the simulated-clock factory of the chosen backend:

* ``database_url`` starting with ``postgresql://`` (or ``postgres://``) ->
  PostgreSQL adapter (pending migrations are applied first unless disabled);
* anything else -> SQLite file (zero-dependency default for development/tests).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
import logging
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from compulab.infrastructure.sqlite_repos import (
    SqliteAssistantRepository,
    SqliteAttendanceRepository,
    SqliteClock,
    SqliteCoordinatorRepository,
    SqliteDatabase,
    SqliteLaboratoryRepository,
    SqliteMachineRepository,
    SqliteMonthlyClosureRepository,
    SqliteNotificationAdapter,
    SqliteReservationRepository,
    SqliteShiftRepository,
    SqliteTariffPolicyRepository,
)

logger = logging.getLogger("compulab.persistence")

POSTGRES_SCHEMES = ("postgresql://", "postgres://")


def is_postgres_url(database_url: str | None) -> bool:
    """Return True when the URL selects the PostgreSQL adapter."""
    return bool(database_url) and str(database_url).strip().lower().startswith(POSTGRES_SCHEMES)


def redact_url(database_url: str) -> str:
    """Hide the password of a database URL so it can be logged."""
    try:
        parts = urlsplit(database_url)
    except ValueError:
        return "<invalid url>"
    if parts.password is None:
        return database_url
    netloc = parts.netloc.replace(f":{parts.password}@", ":***@", 1)
    return urlunsplit(parts._replace(netloc=netloc))


@dataclass(frozen=True)
class PersistenceStore:
    """Database handle plus every repository adapter of one backend."""

    backend: str
    db: Any
    coordinator_repo: Any
    lab_repo: Any
    assistant_repo: Any
    shift_repo: Any
    machine_repo: Any
    reservation_repo: Any
    attendance_repo: Any
    tariff_policy_repo: Any
    closure_repo: Any
    clock_factory: Callable[[Any, datetime], Any]
    notifications: Any = None

    @property
    def shared(self) -> bool:
        """True when other processes may write the same database."""
        return bool(getattr(self.db, "shared", False))

    def make_clock(self, initial_time: datetime) -> Any:
        """Return the persisted simulated clock of this backend."""
        return self.clock_factory(self.db, initial_time)

    def close(self) -> None:
        self.db.close()


def open_sqlite_store(db_path: Path | str) -> PersistenceStore:
    """Open (and create if needed) a SQLite store at ``db_path`` (or ':memory:')."""
    db = SqliteDatabase(db_path)
    return PersistenceStore(
        backend="sqlite",
        db=db,
        coordinator_repo=SqliteCoordinatorRepository(db),
        lab_repo=SqliteLaboratoryRepository(db),
        assistant_repo=SqliteAssistantRepository(db),
        shift_repo=SqliteShiftRepository(db),
        machine_repo=SqliteMachineRepository(db),
        reservation_repo=SqliteReservationRepository(db),
        attendance_repo=SqliteAttendanceRepository(db),
        tariff_policy_repo=SqliteTariffPolicyRepository(db),
        closure_repo=SqliteMonthlyClosureRepository(db),
        clock_factory=SqliteClock,
        notifications=SqliteNotificationAdapter(db),
    )


def open_postgres_store(
    database_url: str,
    auto_migrate: bool = True,
    connect_timeout: int = 5,
    statement_timeout_ms: int = 5000,
    migrations_dir: Path | None = None,
) -> PersistenceStore:
    """Connect to PostgreSQL, apply pending migrations (optional) and build the store."""
    from compulab.infrastructure import postgres_repos as pg
    from compulab.infrastructure.migrations import apply_migrations

    if auto_migrate:
        applied = apply_migrations(database_url, migrations_dir, connect_timeout=connect_timeout)
        if applied:
            logger.info("Applied migrations: %s", ", ".join(applied))
    db = pg.PostgresDatabase(
        database_url,
        connect_timeout=connect_timeout,
        statement_timeout_ms=statement_timeout_ms,
    )
    logger.info("Connected to PostgreSQL at %s", redact_url(database_url))
    return PersistenceStore(
        backend="postgresql",
        db=db,
        coordinator_repo=pg.PostgresCoordinatorRepository(db),
        lab_repo=pg.PostgresLaboratoryRepository(db),
        assistant_repo=pg.PostgresAssistantRepository(db),
        shift_repo=pg.PostgresShiftRepository(db),
        machine_repo=pg.PostgresMachineRepository(db),
        reservation_repo=pg.PostgresReservationRepository(db),
        attendance_repo=pg.PostgresAttendanceRepository(db),
        tariff_policy_repo=pg.PostgresTariffPolicyRepository(db),
        closure_repo=pg.PostgresMonthlyClosureRepository(db),
        clock_factory=pg.PostgresClock,
        notifications=pg.PostgresNotificationAdapter(db),
    )


def open_store(
    database_url: str | None,
    sqlite_path: Path | str,
    **postgres_options: Any,
) -> PersistenceStore:
    """Select the backend from ``database_url`` (PostgreSQL) or fall back to SQLite."""
    if is_postgres_url(database_url):
        return open_postgres_store(str(database_url).strip(), **postgres_options)
    if database_url and str(database_url).startswith("sqlite:///"):
        return open_sqlite_store(str(database_url)[len("sqlite:///") :] or ":memory:")
    if database_url:
        raise ValueError(
            "Unsupported database URL scheme; use postgresql://..., sqlite:///path "
            "or leave it unset for the default SQLite file."
        )
    return open_sqlite_store(sqlite_path)
