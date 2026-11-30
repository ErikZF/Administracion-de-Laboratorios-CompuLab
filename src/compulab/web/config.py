"""Runtime configuration read from environment variables (12-factor).

``Settings()`` holds the historical defaults of ``create_app()`` (SQLite file,
demo clock, Vite CORS origins), so tests and embedders are unaffected by the
environment. ``Settings.from_env()`` is what the WSGI entrypoint and the
development server use.

==============================  ===========================================  =======================
Variable                        Meaning                                      Default
==============================  ===========================================  =======================
COMPULAB_ENV                       development | production | test              development
COMPULAB_DATABASE_URL              postgresql://user[:pass]@host:5432/db        (unset: SQLite file)
COMPULAB_SQLITE_PATH               SQLite file when no PostgreSQL URL is set    data/compulab.db
COMPULAB_SEED                      Load demo data when the database is empty    true
COMPULAB_CLOCK                     real (system time) | demo (simulated clock)  real
COMPULAB_DEMO_ENDPOINTS            Enable POST /api/reset and /api/clock/advance true
COMPULAB_CORS_ORIGINS              Comma-separated allowed origins              Vite dev origins
COMPULAB_LOG_LEVEL                 DEBUG | INFO | WARNING | ERROR               INFO
COMPULAB_LOG_FORMAT                json | text                                  json in production
COMPULAB_AUTO_MIGRATE              Apply pending migrations on start            true
COMPULAB_DB_CONNECT_TIMEOUT        PostgreSQL connect timeout (seconds)         5
COMPULAB_DB_STATEMENT_TIMEOUT_MS   PostgreSQL statement_timeout (ms, 0 = off)   5000
COMPULAB_TRUST_PROXY               Honor X-Forwarded-* from one reverse proxy   false
COMPULAB_FRONTEND_DIR              Built SPA directory                          frontend/dist
==============================  ===========================================  =======================
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
import os
from pathlib import Path

from compulab.infrastructure.persistence import is_postgres_url, redact_url
from compulab.web.seed import DEFAULT_DB_PATH

ENVIRONMENTS = ("development", "production", "test")
LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
LOG_FORMATS = ("json", "text")

DEFAULT_CORS_ORIGINS: tuple[str, ...] = (
    "http://localhost:5173",
    "http://127.0.0.1:5173",
)

_TRUE = frozenset({"1", "true", "yes", "on"})
_FALSE = frozenset({"0", "false", "no", "off"})


class ConfigError(ValueError):
    """Raised at startup when an environment variable has an invalid value."""


def _bool(env: Mapping[str, str], name: str, default: bool) -> bool:
    raw = env.get(name, "").strip().lower()
    if not raw:
        return default
    if raw in _TRUE:
        return True
    if raw in _FALSE:
        return False
    raise ConfigError(f"{name} must be true or false (got {raw!r}).")


def _int(env: Mapping[str, str], name: str, default: int, minimum: int = 0) -> int:
    raw = env.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer (got {raw!r}).") from exc
    if value < minimum:
        raise ConfigError(f"{name} must be >= {minimum} (got {value}).")
    return value


def _choice(env: Mapping[str, str], name: str, choices: tuple[str, ...], default: str) -> str:
    raw = env.get(name, "").strip()
    if not raw:
        return default
    value = raw.upper() if choices is LOG_LEVELS else raw.lower()
    if value not in choices:
        raise ConfigError(f"{name} must be one of {', '.join(choices)} (got {raw!r}).")
    return value


@dataclass(frozen=True)
class Settings:
    """Immutable application settings."""

    env: str = "development"
    database_url: str | None = None
    sqlite_path: Path | str = DEFAULT_DB_PATH
    seed: bool = True
    use_real_clock: bool = False
    demo_endpoints: bool = True
    demo_staff: bool = False
    secret_key: str = "compulab-dev-secret-change-in-prod"
    cors_origins: tuple[str, ...] = DEFAULT_CORS_ORIGINS
    log_level: str = "INFO"
    log_format: str = "text"
    auto_migrate: bool = True
    db_connect_timeout: int = 5
    db_statement_timeout_ms: int = 5000
    trust_proxy: bool = False
    frontend_dir: Path | None = None
    max_content_length: int = 1024 * 1024

    @property
    def is_production(self) -> bool:
        return self.env == "production"

    @property
    def backend(self) -> str:
        return "postgresql" if is_postgres_url(self.database_url) else "sqlite"

    def store_options(self) -> dict[str, object]:
        """Keyword arguments for the PostgreSQL store (ignored by SQLite)."""
        if self.backend != "postgresql":
            return {}
        return {
            "auto_migrate": self.auto_migrate,
            "connect_timeout": self.db_connect_timeout,
            "statement_timeout_ms": self.db_statement_timeout_ms,
        }

    def with_overrides(self, **changes: object) -> Settings:
        return replace(self, **changes)  # type: ignore[arg-type]

    def describe(self) -> dict[str, object]:
        """Loggable summary without secrets."""
        return {
            "env": self.env,
            "backend": self.backend,
            "database": redact_url(self.database_url) if self.database_url else str(self.sqlite_path),
            "seed": self.seed,
            "clock": "real" if self.use_real_clock else "demo",
            "demo_endpoints": self.demo_endpoints,
            "demo_staff": self.demo_staff,
            "cors_origins": list(self.cors_origins),
            "trust_proxy": self.trust_proxy,
        }

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> Settings:
        """Build settings from environment variables, failing fast on invalid values."""
        env = os.environ if environ is None else environ
        app_env = _choice(env, "COMPULAB_ENV", ENVIRONMENTS, "development")
        database_url = env.get("COMPULAB_DATABASE_URL", "").strip() or None
        clock = _choice(env, "COMPULAB_CLOCK", ("real", "demo"), "real")
        cors_raw = env.get("COMPULAB_CORS_ORIGINS")
        cors_origins = (
            tuple(o.strip().rstrip("/") for o in cors_raw.split(",") if o.strip())
            if cors_raw is not None
            else DEFAULT_CORS_ORIGINS
        )
        frontend_raw = env.get("COMPULAB_FRONTEND_DIR", "").strip()
        secret_key = (
            env.get("COMPULAB_SECRET_KEY", "").strip()
            or "compulab-dev-secret-change-in-prod"
        )
        seed_enabled = _bool(env, "COMPULAB_SEED", True)
        return cls(
            env=app_env,
            database_url=database_url,
            sqlite_path=env.get("COMPULAB_SQLITE_PATH", "").strip() or DEFAULT_DB_PATH,
            seed=seed_enabled,
            use_real_clock=clock == "real",
            demo_endpoints=_bool(env, "COMPULAB_DEMO_ENDPOINTS", app_env != "production"),
            demo_staff=_bool(env, "COMPULAB_DEMO_STAFF", app_env != "production" and seed_enabled),
            secret_key=secret_key,
            cors_origins=cors_origins,
            log_level=_choice(env, "COMPULAB_LOG_LEVEL", LOG_LEVELS, "INFO"),
            log_format=_choice(
                env, "COMPULAB_LOG_FORMAT", LOG_FORMATS, "json" if app_env == "production" else "text"
            ),
            auto_migrate=_bool(env, "COMPULAB_AUTO_MIGRATE", True),
            db_connect_timeout=_int(env, "COMPULAB_DB_CONNECT_TIMEOUT", 5, minimum=1),
            db_statement_timeout_ms=_int(env, "COMPULAB_DB_STATEMENT_TIMEOUT_MS", 5000),
            trust_proxy=_bool(env, "COMPULAB_TRUST_PROXY", False),
            frontend_dir=Path(frontend_raw) if frontend_raw else None,
        )
