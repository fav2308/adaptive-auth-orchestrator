.PHONY: install lint type test up down run

install:
	pip install -e ".[dev]"
	pre-commit install

lint:
	ruff check . && ruff format --check .

type:
	mypy src

test:
	pytest -m "not integration"

up:
	cp -n .env.example .env || true
	docker compose up --build -d

down:
	docker compose down -v

run:
	uvicorn orchestrator.main:app --reload
