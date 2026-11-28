#!/bin/sh
# SGLab container entrypoint: apply pending database migrations, then exec the
# command (gunicorn by default) as PID 1 so it receives SIGTERM directly.
set -eu

case "${SGLAB_DATABASE_URL:-}" in
  postgresql://*|postgres://*)
    if [ "${SGLAB_MIGRATE_ON_START:-true}" = "true" ]; then
      python -m sglab.infrastructure.migrations upgrade --wait "${SGLAB_DB_WAIT_SECONDS:-60}"
    fi
    ;;
  *)
    echo "sglab: SGLAB_DATABASE_URL is not PostgreSQL; using the SQLite fallback (single worker)." >&2
    ;;
esac

exec "$@"
