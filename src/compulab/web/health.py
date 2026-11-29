"""Health endpoints for container orchestration and load balancers.

* ``GET /api/health`` - liveness: the process answers HTTP. Never touches the
  database, so a database outage does not get healthy containers restarted.
* ``GET /api/health/ready`` - readiness: the process can serve traffic (the
  database answers ``SELECT 1``). Returns 503 when it cannot.

Both return JSON with ``Cache-Control: no-store`` and do not take the runtime
lock, so they stay responsive while a long request is being served.
"""

from __future__ import annotations

from http import HTTPStatus
import logging
import time

from flask import Blueprint, Response, current_app, jsonify

from compulab import __version__

health_bp = Blueprint("health", __name__, url_prefix="/api/health")
logger = logging.getLogger("compulab.health")

_STARTED_AT = time.monotonic()


def _no_store(response: Response) -> Response:
    response.headers["Cache-Control"] = "no-store"
    return response


@health_bp.get("")
def liveness() -> tuple[Response, int]:
    """Liveness probe."""
    settings = current_app.config["COMPULAB_SETTINGS"]
    payload = {
        "status": "ok",
        "service": "compulab",
        "version": __version__,
        "environment": settings.env,
        "uptime_seconds": round(time.monotonic() - _STARTED_AT, 1),
    }
    return _no_store(jsonify(payload)), int(HTTPStatus.OK)


@health_bp.get("/ready")
def readiness() -> tuple[Response, int]:
    """Readiness probe: checks the database connection."""
    runtime = current_app.config["COMPULAB_RUNTIME"]
    db = runtime.container.db
    check: dict[str, object] = {"backend": runtime.backend}
    started = time.perf_counter()
    try:
        db.ping()
        check["status"] = "ok"
        schema_version = db.schema_version()
        if schema_version is not None:
            check["schema_version"] = schema_version
    except Exception as exc:  # noqa: BLE001 - any failure means "not ready"
        logger.warning("Readiness check failed: %s", exc.__class__.__name__)
        check["status"] = "error"
        check["error"] = exc.__class__.__name__
    check["latency_ms"] = round((time.perf_counter() - started) * 1000, 2)

    ready = check["status"] == "ok"
    payload = {
        "status": "ready" if ready else "unavailable",
        "version": __version__,
        "checks": {"database": check},
    }
    status = HTTPStatus.OK if ready else HTTPStatus.SERVICE_UNAVAILABLE
    return _no_store(jsonify(payload)), int(status)
