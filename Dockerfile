# syntax=docker/dockerfile:1
#
# CompuLab container image (100 % open source: Node, Python, Flask, Gunicorn, psycopg).
#
#   make image          (passes VERSION from src/compulab/__init__.py)
#   docker build -t compulab:local --build-arg VERSION=1.0.0 .
#
# Stage 1 builds the React/Vite SPA; stage 2 is the Python runtime that serves
# the API and the built SPA with gunicorn, as an unprivileged user.

ARG PYTHON_VERSION=3.12
ARG NODE_VERSION=22

# ---------------------------------------------------------------------------
# Stage 1: frontend build
# ---------------------------------------------------------------------------
FROM node:${NODE_VERSION}-alpine AS frontend
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---------------------------------------------------------------------------
# Stage 2: runtime
# ---------------------------------------------------------------------------
FROM python:${PYTHON_VERSION}-slim AS runtime

ARG VERSION=dev
ARG VCS_REF=unknown
ARG BUILD_DATE=unknown

LABEL org.opencontainers.image.title="CompuLab" \
      org.opencontainers.image.description="Sistema de Gestión de Laboratorios - Escuela de Computación" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${VCS_REF}" \
      org.opencontainers.image.created="${BUILD_DATE}"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/app/src \
    COMPULAB_ENV=production \
    PORT=8000 \
    TZ=America/Costa_Rica

RUN groupadd --system --gid 10001 compulab \
    && useradd --system --uid 10001 --gid compulab --home-dir /app --no-create-home \
       --shell /usr/sbin/nologin compulab

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Same layout as the repository, so default paths (frontend/dist, db/migrations,
# data/) resolve identically in development and in the container.
COPY src/ ./src/
COPY db/ ./db/
COPY gunicorn.conf.py ./
COPY docker/entrypoint.sh /usr/local/bin/compulab-entrypoint
COPY --from=frontend /build/frontend/dist ./frontend/dist

RUN chmod 0755 /usr/local/bin/compulab-entrypoint \
    && mkdir -p /app/data \
    && chown compulab:compulab /app/data

USER compulab:compulab
EXPOSE 8000

# Liveness only (no database round-trip); readiness is /api/health/ready.
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --start-interval=2s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen(f\"http://127.0.0.1:{os.environ.get('PORT', '8000')}/api/health\", timeout=4)"]

ENTRYPOINT ["compulab-entrypoint"]
CMD ["gunicorn", "--config", "/app/gunicorn.conf.py", "compulab.web.wsgi:app"]
