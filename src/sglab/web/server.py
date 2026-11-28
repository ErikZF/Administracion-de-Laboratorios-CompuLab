"""CLI entrypoint for running the SGLab Flask development server.

For production use the WSGI entrypoint with gunicorn (``sglab.web.wsgi:app``).
Environment variables (``SGLAB_*``, see ``sglab.web.config``) are honored here too;
command-line flags win over them.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from sglab.web.app import create_app
from sglab.web.config import Settings
from sglab.web.logging_config import configure_logging
from sglab.web.serializers import SGLabRuntime, build_state_payload

__all__ = ["SGLabRuntime", "build_state_payload", "create_app", "main"]


def main() -> None:
    """CLI entry point for running the SGLab Flask web server."""
    parser = argparse.ArgumentParser(description="Run the Laboratorios Tec web server.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Bind port (default: 8000)")
    parser.add_argument(
        "--frontend-dir",
        type=Path,
        default=None,
        help="Path to built frontend directory (default: frontend/dist)",
    )
    parser.add_argument(
        "--demo-clock",
        action="store_true",
        help="Use deterministic demo clock instead of real local system time.",
    )
    args = parser.parse_args()

    settings = Settings.from_env()
    if args.demo_clock:
        settings = settings.with_overrides(use_real_clock=False)
    configure_logging(settings.log_level, settings.log_format)

    app = create_app(frontend_dir=args.frontend_dir, settings=settings)
    print(
        f"Laboratorios Tec Flask server listening on http://{args.host}:{args.port} "
        f"(backend: {settings.backend})"
    )
    app.run(host=args.host, port=args.port, threaded=True, use_reloader=False)


if __name__ == "__main__":
    main()
