"""Gunicorn configuration for CompuLab (read from the environment, 12-factor).

    gunicorn --config gunicorn.conf.py compulab.web.wsgi:app

Workers: each worker keeps one database connection and serializes its own
requests, so throughput scales with processes. With PostgreSQL every worker
shares state through the database (default 2 workers). With the SQLite
fallback a single worker is forced, because SQLite caches the simulated clock
in-process and a file database must not be shared by several writers.
"""

from __future__ import annotations

import os


def _int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    return int(raw) if raw else default


_uses_postgres = os.environ.get("COMPULAB_DATABASE_URL", "").strip().lower().startswith(
    ("postgresql://", "postgres://")
)

bind = os.environ.get("GUNICORN_BIND", f"0.0.0.0:{_int('PORT', 8000)}")
workers = _int("WEB_CONCURRENCY", 2) if _uses_postgres else 1
worker_class = "gthread"
threads = _int("GUNICORN_THREADS", 4)
# Requests are short; a stuck worker is killed and replaced after this many seconds.
timeout = _int("GUNICORN_TIMEOUT", 30)
graceful_timeout = _int("GUNICORN_GRACEFUL_TIMEOUT", 30)
keepalive = _int("GUNICORN_KEEPALIVE", 5)
# Recycle workers periodically to bound memory growth (jitter avoids restarting all at once).
max_requests = _int("GUNICORN_MAX_REQUESTS", 5000)
max_requests_jitter = _int("GUNICORN_MAX_REQUESTS_JITTER", 500)
# Keep the default backlog small enough to shed load instead of queueing for minutes.
backlog = _int("GUNICORN_BACKLOG", 256)
# Each worker builds its own runtime (and database connection) after fork.
preload_app = False
# Heartbeat files on tmpfs: avoids false worker timeouts on slow container disks.
worker_tmp_dir = "/dev/shm" if os.path.isdir("/dev/shm") else None

# Logs to stdout/stderr for the container runtime.
accesslog = "-"
errorlog = "-"
loglevel = os.environ.get("COMPULAB_LOG_LEVEL", "info").lower()
access_log_format = (
    '%(h)s "%(r)s" %(s)s %(B)s %(M)sms req_id=%({x-request-id}o)s ua="%(a)s"'
)
# Trust X-Forwarded-* only from these addresses (the TEC reverse proxy).
forwarded_allow_ips = os.environ.get("FORWARDED_ALLOW_IPS", "127.0.0.1")
proxy_allow_ips = forwarded_allow_ips
# Gunicorn >= 26 opens a control socket under $HOME by default; the container
# root filesystem is read-only and the interface is not used.
control_socket_disable = True
