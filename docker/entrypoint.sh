#!/bin/sh
# CompuLab container entrypoint: apply pending database migrations, then exec the
# command (gunicorn by default) as PID 1 so it receives SIGTERM directly.
set -eu

case "${COMPULAB_DATABASE_URL:-}" in
  postgresql://*|postgres://*)
    if [ "${COMPULAB_MIGRATE_ON_START:-true}" = "true" ]; then
      python -m compulab.infrastructure.migrations upgrade --wait "${COMPULAB_DB_WAIT_SECONDS:-60}"
    fi
    ;;
  *)
    echo "compulab: COMPULAB_DATABASE_URL is not PostgreSQL; using the SQLite fallback (single worker)." >&2
    ;;
esac

exec "$@"
