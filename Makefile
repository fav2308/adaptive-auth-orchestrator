.PHONY: install lint type test test-integration migrate seed-prices up down run

TEST_DATABASE_URL ?= postgresql://orchestrator:orchestrator@localhost:5432/orchestrator_test
TEST_REDIS_URL ?= redis://localhost:6379/15

install:
	pip install -e ".[dev]"
	pre-commit install

lint:
	ruff check . && ruff format --check .

type:
	mypy src

test:
	pytest -m "not integration"

# Needs Postgres + Redis (e.g. `make up`); see tests/integration/conftest.py
test-integration:
	AAO_TEST_DATABASE_URL=$(TEST_DATABASE_URL) AAO_TEST_REDIS_URL=$(TEST_REDIS_URL) \
	pytest -m integration --no-cov

migrate:
	python -m orchestrator.infra.migrate

# Load the SYNTHETIC price catalog into Postgres (no-op if already loaded).
APPROVED_BY ?= local
seed-prices:
	python -m orchestrator.cli prices seed --approved-by $(APPROVED_BY)

up:
	cp -n .env.example .env || true
	docker compose up --build -d

down:
	docker compose down -v

run:
	uvicorn orchestrator.main:app --reload
