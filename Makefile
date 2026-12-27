PHONY_WEB := web-install web-dev web-check web-e2e demo-gif demo-video
PHONY_BANK := bank-install bank-test bank-up
PHONY_MOBILE := mobile-install mobile-check mobile-start
.PHONY: $(PHONY_WEB) $(PHONY_BANK) $(PHONY_MOBILE) install lint type test test-integration eval eval-fake up-tracing trace-purge migrate seed lake lake-export features backtest shadow-report sla-report load-check up down run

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

# Load the SYNTHETIC price catalog and consumer registry into Postgres (no-op if loaded).
APPROVED_BY ?= local
seed:
	python -m orchestrator.cli prices seed --approved-by $(APPROVED_BY)
	python -m orchestrator.cli consumers seed --approved-by $(APPROVED_BY)
	python -m orchestrator.cli apikeys seed-demo --approved-by $(APPROVED_BY)
	python -m orchestrator.cli policies seed --approved-by $(APPROVED_BY)

# Generate the SYNTHETIC lake (Parquet, partitioned by day) under data/lake (git-ignored).
lake:
	python -m orchestrator.cli lake generate --out data/lake --overwrite

# Append new decisions, costs and challenge attempts from Postgres to data/lake (incremental).
lake-export:
	python -m orchestrator.cli lake export --out data/lake

# Compute behavioral features from data/lake and load them into Redis (AAO_REDIS_URL).
features:
	python -m orchestrator.cli features materialize --lake data/lake

# Compare scorer+policy candidates on the last 14 days of data/lake (labels count, never decide).
backtest:
	python -m orchestrator.cli backtest --lake data/lake

# Shadow policy report and promotion criteria over data/lake (ADR-0029); export first.
# 40 added manual reviews per day: the review team's capacity (product owner, 2026-12-17).
REVIEW_CAPACITY ?= 40
shadow-report:
	python -m orchestrator.cli policies shadow-report --lake data/lake --review-capacity $(REVIEW_CAPACITY)

# Provider SLA report over data/lake (ADR-0030): breaches and estimated credits; export first.
sla-report:
	python -m orchestrator.cli providers sla-report --lake data/lake

# Decision p95 under SYNTHETIC load, simulators calibrated on the SLAs (ADR-0030); in memory.
load-check:
	python -m orchestrator.cli providers load-check --events 1000 --concurrency 50

# Agent evals (ADR-0036): by hand only, never in CI. Real model with your own credential
# (`ant auth login` or ANTHROPIC_API_KEY), at most US$ 5 per run.
EVAL_MAX_USD ?= 5
eval:
	python -m orchestrator.evals run --backend anthropic --max-usd $(EVAL_MAX_USD)

# The same harness with the template LLM: free, checks the plumbing.
eval-fake:
	python -m orchestrator.evals run --backend fake

# Optional LLM tracing (ADR-0037): the stack plus a self-hosted Langfuse on localhost:3000.
# Then set the AAO_LANGFUSE_* lines of .env (see .env.example) and restart the api.
up-tracing:
	cp -n .env.example .env || true
	docker compose --profile tracing up --build -d

# Delete Langfuse traces older than AAO_TRACE_RETENTION_DAYS (30); run daily while tracing.
trace-purge:
	python -m orchestrator.cli tracing purge

up:
	cp -n .env.example .env || true
	docker compose up --build -d

down:
	docker compose --profile tracing down -v

run:
	uvicorn orchestrator.main:app --reload

# Orla, the simulated bank (bank/, ADR-0052): its own package, tests and database.
# bank-test needs Postgres for the store tests and the 90% floor (e.g. `make up`, whose init
# script creates bank_test); BANK_E2E_ORCHESTRATOR_URL=http://localhost:8000 adds the e2e.
BANK_TEST_DATABASE_URL ?= postgresql://bank:bank@localhost:5432/bank_test
bank-install:
	pip install -e "bank[dev]"

bank-test:
	cd bank && ruff check . && ruff format --check . && mypy src tests \
	&& BANK_TEST_DATABASE_URL=$(BANK_TEST_DATABASE_URL) pytest

bank-up:
	cp -n .env.example .env || true
	docker compose up --build -d api bank

# Orla app (mobile/, React Native + Expo, run with Expo Go; ADR-0052). It talks only to the
# bank (make up or make bank-up). On a phone, point it at this machine's LAN IP, e.g.
# EXPO_PUBLIC_BANK_URL=http://192.168.0.10:8100 make mobile-start
mobile-install:
	cd mobile && npm ci

mobile-check:
	cd mobile && npm run check

mobile-start:
	cd mobile && npx expo start

# Operator dashboard (web/, Next.js). web-dev needs the API (make run) and an operator key, e.g.
# AAO_OPERATOR_KEY=aaop_demofinops_demo-finops-synthetic-not-secret-0000 make web-dev
web-install:
	cd web && npm ci

web-dev:
	cd web && npm run dev

web-check:
	cd web && npm run check && npm run build

# Browser tests of the guided tours, against a mock operator API (needs web-check's build).
web-e2e:
	cd web && npm run e2e

# Rebuild docs/assets/demo.gif and demo.pt-BR.gif: a scripted walkthrough (mock API, light
# theme) recorded and turned into GIFs, in English and Portuguese. Needs ffmpeg. Dark theme:
# DEMO_VARIANTS="en-US:dark pt-BR:dark" make demo-gif
demo-gif:
	cd web && npm run build && DEMO_VARIANTS="$(DEMO_VARIANTS)" npm run demo-gif

# Rebuild the Orla demo videos: the Orla app (Expo web export, a recording target only) and the
# dashboard on a real local stack in memory mode (policy-v5, demo scenarios, shadow scoring),
# SYNTHETIC data, headless. Two variants, en-US and pt-BR each: new_wifi
# (docs/assets/orla-demo[.pt-BR].mp4 and a GIF of each) and sim_swap
# (docs/assets/orla-demo-simswap[.pt-BR].mp4). Needs ffmpeg, Playwright's Chromium, web/ and
# mobile/ installed and a Python with the orchestrator and the bank (make install,
# make bank-install). Ports 8910-8950 free on 127.0.0.1.
# One variant or language: DEMO_VIDEOS=sim_swap DEMO_LOCALES=pt-BR.
DEMO_PYTHON ?= python
demo-video:
	cd web && npm run build
	DEMO_PYTHON="$(DEMO_PYTHON)" DEMO_VIDEOS="$(DEMO_VIDEOS)" DEMO_LOCALES="$(DEMO_LOCALES)" node demo/record.mjs
