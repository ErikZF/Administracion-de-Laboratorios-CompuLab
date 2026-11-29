# Common developer and operations tasks. Run `make help` for the list.

PYTHON ?= python3
export PYTHONPATH := src
VERSION := $(shell PYTHONPATH=src $(PYTHON) -c "import compulab; print(compulab.__version__)")
IMAGE ?= compulab
COMPOSE ?= docker compose

.DEFAULT_GOAL := help
.PHONY: help install install-dev check test lint test-postgres run serve migrate migrate-status frontend image up up-dev down logs ps version

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-16s %s\n", $$1, $$2}'

version: ## Print the application version (src/compulab/__init__.py)
	@echo $(VERSION)

install: ## Install runtime dependencies
	$(PYTHON) -m pip install -r requirements.txt

install-dev: ## Install runtime + development dependencies
	$(PYTHON) -m pip install -r requirements-dev.txt

check: ## Fitness functions (FF-01..03) + full unit/integration suite
	$(PYTHON) scripts/check.py

test: ## Unit and integration tests only
	$(PYTHON) -m unittest discover -s tests -v

lint: ## Static checks with ruff
	$(PYTHON) -m ruff check .

test-postgres: ## PostgreSQL adapter tests (needs COMPULAB_TEST_DATABASE_URL)
	@test -n "$$COMPULAB_TEST_DATABASE_URL" || (echo "Set COMPULAB_TEST_DATABASE_URL=postgresql://..." && exit 1)
	$(PYTHON) -m unittest tests.test_postgres_repos -v

run: ## Development server on http://127.0.0.1:8000 (SQLite unless COMPULAB_DATABASE_URL is set)
	$(PYTHON) -m compulab.web.server --port 8000

serve: ## Production server (gunicorn) with the current environment
	$(PYTHON) -m gunicorn --config gunicorn.conf.py compulab.web.wsgi:app

migrate: ## Apply pending PostgreSQL migrations (COMPULAB_DATABASE_URL)
	$(PYTHON) -m compulab.infrastructure.migrations upgrade

migrate-status: ## List applied/pending migrations
	$(PYTHON) -m compulab.infrastructure.migrations status

frontend: ## Rebuild the SPA into frontend/dist
	cd frontend && npm ci && npm run build

image: ## Build the container image
	docker build --build-arg VERSION=$(VERSION) --build-arg VCS_REF=$$(git rev-parse --short HEAD 2>/dev/null || echo unknown) -t $(IMAGE):$(VERSION) -t $(IMAGE):local .

up: ## Start PostgreSQL + app with docker compose (needs .env)
	$(COMPOSE) up -d --build

up-dev: ## Same, with the development overrides (demo clock, DB on localhost:5432)
	$(COMPOSE) -f docker-compose.yml -f compose.dev.yml up -d --build

down: ## Stop the stack (data volume is kept)
	$(COMPOSE) down

logs: ## Follow application logs
	$(COMPOSE) logs -f app

ps: ## Show stack status and health
	$(COMPOSE) ps
