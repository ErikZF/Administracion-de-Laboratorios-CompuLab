"""Flask application factory, CORS configuration, and SPA static serving."""

from __future__ import annotations

import base64
import hashlib
from http import HTTPStatus
import logging
from pathlib import Path
import re
import time
import uuid

from flask import Flask, Response, g, jsonify, make_response, request, send_file

from compulab.domain.exceptions import DomainError
from compulab.web.config import DEFAULT_CORS_ORIGINS, Settings
from compulab.web.health import health_bp
from compulab.web.routes import api_bp
from compulab.web.serializers import DEFAULT_FRONTEND_DIR, ERROR_MAPPING, CompuLabRuntime

logger = logging.getLogger("compulab.web")

ALLOWED_CORS_ORIGINS = frozenset(DEFAULT_CORS_ORIGINS)

# Endpoints that only make sense for demos/acceptance tests (COMPULAB_DEMO_ENDPOINTS).
DEMO_ENDPOINTS = frozenset({"/api/reset", "/api/clock/advance"})

_INLINE_SCRIPT_RE = re.compile(
    r"<script(?![^>]*\bsrc\s*=)[^>]*>(?P<body>.*?)</script>", re.IGNORECASE | re.DOTALL
)
_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


def _inline_script_hashes(index_file: Path) -> list[str]:
    """CSP hashes of the inline scripts of the built index.html (e.g. the theme bootstrap)."""
    try:
        html = index_file.read_text(encoding="utf-8")
    except OSError:
        return []
    return [
        "'sha256-" + base64.b64encode(hashlib.sha256(m.group("body").encode("utf-8")).digest()).decode() + "'"
        for m in _INLINE_SCRIPT_RE.finditer(html)
        if m.group("body").strip()
    ]


def build_content_security_policy(index_file: Path) -> str:
    """Strict CSP for the SPA: everything same-origin; the only inline code allowed is
    the hashed theme bootstrap script of index.html (the frontend loads no external
    fonts, stylesheets or scripts)."""
    script_src = " ".join(["'self'", *_inline_script_hashes(index_file)])
    return "; ".join(
        (
            "default-src 'self'",
            f"script-src {script_src}",
            "style-src 'self'",
            "font-src 'self'",
            "img-src 'self' data:",
            "connect-src 'self'",
            "object-src 'none'",
            "base-uri 'self'",
            "form-action 'self'",
            "frame-ancestors 'none'",
        )
    )


def _apply_cors_headers(
    response: Response, origin: str | None, allowed: frozenset[str] = ALLOWED_CORS_ORIGINS
) -> Response:
    if origin and origin in allowed:
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Vary"] = "Origin"
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
        response.headers["Access-Control-Expose-Headers"] = "Content-Disposition"
    return response


def _json_error(status: HTTPStatus, message: str, code: str) -> tuple[Response, int]:
    return jsonify({"error": message, "code": code}), int(status)


def create_app(
    frontend_dir: Path | None = None,
    runtime: CompuLabRuntime | None = None,
    db_path: Path | str | None = None,
    use_real_clock: bool = False,
    settings: Settings | None = None,
) -> Flask:
    """Create and configure the CompuLab Flask application.

    Without ``settings`` the historical defaults apply (SQLite file, demo clock),
    regardless of the environment; ``compulab.web.wsgi`` passes ``Settings.from_env()``.
    Explicit ``db_path``/``use_real_clock``/``frontend_dir`` arguments win over settings.
    """
    cfg = settings or Settings()
    if db_path is not None:
        cfg = cfg.with_overrides(database_url=None, sqlite_path=db_path)
    if use_real_clock:
        cfg = cfg.with_overrides(use_real_clock=True)

    resolved_frontend_dir = (frontend_dir or cfg.frontend_dir or DEFAULT_FRONTEND_DIR).resolve()
    app_runtime = runtime or CompuLabRuntime(
        frontend_dir=resolved_frontend_dir,
        db_path=cfg.sqlite_path,
        use_real_clock=cfg.use_real_clock,
        database_url=cfg.database_url,
        seed=cfg.seed,
        demo_staff=cfg.demo_staff,
        store_options=cfg.store_options(),
    )
    if cfg.is_production and cfg.seed:
        logger.warning(
            "Demo data seeding is enabled in production: seeded accounts share the default "
            "demo password. Set COMPULAB_SEED=false once real users are loaded."
        )

    app = Flask(__name__, static_folder=None)
    app.config["COMPULAB_RUNTIME"] = app_runtime
    app.config["COMPULAB_SETTINGS"] = cfg
    app.config["FRONTEND_DIST_DIR"] = resolved_frontend_dir
    app.config["MAX_CONTENT_LENGTH"] = cfg.max_content_length
    app.json.ensure_ascii = False
    app.json.sort_keys = False

    if cfg.trust_proxy:
        from werkzeug.middleware.proxy_fix import ProxyFix

        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)  # type: ignore[method-assign]

    cors_origins = frozenset(cfg.cors_origins)
    csp = build_content_security_policy(resolved_frontend_dir / "index.html") if cfg.is_production else None

    app.register_blueprint(health_bp)
    app.register_blueprint(api_bp)

    @app.before_request
    def _handle_cors_preflight() -> Response | tuple[Response, int] | None:
        g.request_started = time.perf_counter()
        incoming_id = request.headers.get("X-Request-ID", "")
        g.request_id = incoming_id if _REQUEST_ID_RE.match(incoming_id) else uuid.uuid4().hex
        if request.method == "OPTIONS":
            resp = make_response("", int(HTTPStatus.NO_CONTENT))
            return _apply_cors_headers(resp, request.headers.get("Origin"), cors_origins)
        if not cfg.demo_endpoints and request.path.rstrip("/") in DEMO_ENDPOINTS:
            return _json_error(
                HTTPStatus.NOT_FOUND,
                f"Endpoint {request.path} is disabled in this deployment.",
                "NOT_FOUND",
            )
        if request.path.startswith("/api/") and not request.path.startswith("/api/health"):
            # Another worker/replica may have changed shared caches (PostgreSQL only).
            app_runtime.sync_shared_state()
        return None

    @app.after_request
    def _add_response_headers(response: Response) -> Response:
        _apply_cors_headers(response, request.headers.get("Origin"), cors_origins)
        if (
            (request.path.startswith("/api/") and response.mimetype == "application/json")
            or response.mimetype == "text/html"
        ):
            response.headers["Cache-Control"] = "no-store"
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if csp is not None:
            response.headers.setdefault("Content-Security-Policy", csp)
            response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
            response.headers.setdefault(
                "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
            )
        request_id = getattr(g, "request_id", None)
        if request_id:
            response.headers["X-Request-ID"] = request_id
        return response

    @app.errorhandler(DomainError)
    def _handle_domain_error(exc: DomainError) -> tuple[Response, int]:
        # Raised outside a use case (e.g. a database constraint translated by an adapter).
        status, code = ERROR_MAPPING.get(type(exc), (int(HTTPStatus.BAD_REQUEST), "DOMAIN_ERROR"))
        return jsonify({"error": str(exc), "code": code}), status

    @app.errorhandler(413)
    def _handle_too_large(_exc: Exception) -> tuple[Response, int]:
        return _json_error(
            HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
            f"Request body exceeds {cfg.max_content_length} bytes.",
            "INVALID_REQUEST",
        )

    @app.errorhandler(500)
    def _handle_internal_error(exc: Exception) -> tuple[Response, int]:
        original = getattr(exc, "original_exception", None) or exc
        logger.error(
            "Unhandled error on %s %s (request_id=%s)",
            request.method,
            request.path,
            getattr(g, "request_id", "-"),
            exc_info=(type(original), original, original.__traceback__),
        )
        return _json_error(
            HTTPStatus.INTERNAL_SERVER_ERROR,
            "Internal server error.",
            "INTERNAL_ERROR",
        )

    @app.errorhandler(404)
    def _handle_not_found(_exc: Exception) -> tuple[Response, int]:
        return (
            jsonify(
                {
                    "error": f"Endpoint {request.path} not found.",
                    "code": "NOT_FOUND",
                }
            ),
            int(HTTPStatus.NOT_FOUND),
        )

    @app.errorhandler(405)
    def _handle_method_not_allowed(_exc: Exception) -> tuple[Response, int]:
        return (
            jsonify(
                {
                    "error": f"Method {request.method} not allowed for {request.path}.",
                    "code": "INVALID_REQUEST",
                }
            ),
            int(HTTPStatus.METHOD_NOT_ALLOWED),
        )

    @app.get("/api/<path:_subpath>")
    @app.post("/api/<path:_subpath>")
    def _unmatched_api(_subpath: str) -> tuple[Response, int]:
        return (
            jsonify(
                {
                    "error": f"Endpoint {request.path} not found.",
                    "code": "NOT_FOUND",
                }
            ),
            int(HTTPStatus.NOT_FOUND),
        )

    @app.get("/", defaults={"rel_path": ""})
    @app.get("/<path:rel_path>")
    def _serve_spa(rel_path: str) -> Response | tuple[Response, int]:
        dist_dir: Path = app.config["FRONTEND_DIST_DIR"]
        index_file = dist_dir / "index.html"

        if not index_file.is_file():
            message = (
                "Frontend build not found at frontend/dist/. "
                "Run 'npm run build' inside frontend/ or use the Vite dev server at http://localhost:5173."
            )
            if request.accept_mimetypes.best == "application/json":
                return jsonify({"status": "frontend_not_built", "message": message}), int(
                    HTTPStatus.OK
                )
            html = (
                "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
                "<title>Laboratorios Tec API Server</title></head><body>"
                "<h1>Laboratorios Tec Flask API Server</h1>"
                f"<p>{message}</p>"
                "<p>API endpoints are available under <code>/api/*</code>.</p>"
                "</body></html>"
            )
            return Response(html, status=int(HTTPStatus.OK), mimetype="text/html; charset=utf-8")

        if rel_path:
            target = (dist_dir / rel_path).resolve()
            if dist_dir in target.parents and target.is_file():
                return send_file(target)

        return send_file(index_file, mimetype="text/html")

    return app
