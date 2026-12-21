.PHONY: help sync test load-test coverage lint format format-check gen-openapi typecheck check build run-departures run-weather run-server run-agent db-up db-down db-migrate db-revision db-downgrade clean

help: ## Show available targets
	@grep -E '^[a-zA-Z_-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  %-16s %s\n", $$1, $$2}'

sync: ## Install dependencies
	uv sync

test: ## Run tests
	uv run pytest

load-test: ## Load test the locations API (needs a running server: make run-server)
	uv run --env-file .env --project tests/load locust -f tests/load/locustfile.py --headless -u 1 -r 1 -t 60s --host http://localhost:8000

coverage: ## Run tests with coverage report
	uv run pytest --cov=commute --cov-report=term-missing

lint: ## Lint with ruff
	uv run ruff check src tests

format: ## Format with ruff
	uv run ruff format src tests

format-check: ## Check formatting without changing files
	uv run ruff format --check src tests

gen-openapi: ## Generate OpenAPI spec
	uv run python src/commute/scripts/export_openapi.py

typecheck: ## Type-check with ty
	uv run ty check src tests

check: lint format-check typecheck test ## Run all non-mutating checks

build: ## Build the sdist and wheel
	uv build

run-departures: ## Print live departures (needs DIGITRANSIT_API_KEY)
	uv run python -m commute.clients.digitransit

run-weather: ## Print current weather for the default location
	uv run python -m commute.clients.weather

run-server: ## Starts the commute server and blocks until interrupted.
	uv run --env-file .env fastapi dev src/commute/main.py

run-agent: ## Print LLM response, requires the server to be running and keys are configured
	PYDANTIC_AI_NO_BANNER=1 uv run --env-file .env python -m commute.agent

db-up: ## Start the PostgreSQL container (needs .env with POSTGRES_* values)
	docker compose --env-file .env up -d --wait postgres

db-down: ## Stop the PostgreSQL container, keeping its data
	docker compose --env-file .env down

db-migrate: ## Apply all database migrations (needs DATABASE_URL in .env)
	uv run --env-file .env alembic upgrade head

db-revision: ## Create a migration from model changes: make db-revision m="message"
	uv run --env-file .env alembic revision --autogenerate -m "$(m)"

db-downgrade: ## Roll back the most recent migration
	uv run --env-file .env alembic downgrade -1

clean: ## Remove caches and build output
	rm -rf .pytest_cache .ruff_cache .ty_cache dist .coverage htmlcov
	find src tests -name __pycache__ -type d -prune -exec rm -rf {} +
