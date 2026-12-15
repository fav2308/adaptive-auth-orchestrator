# ADR-0001: Technology stack
**Status:** Accepted · **Date:** 2026-12-15

## Context
We need a stack that fits an AI-centered fintech, is well supported by coding agents, and is
credible for production.

## Decision
- **Backend:** Python 3.12 + FastAPI + Pydantic v2 (typed, async, OpenAPI)
- **Data:** PostgreSQL (ACID for decisions/cost/audit), Redis (online features, idempotency, rate limits)
- **Agents:** LangGraph (stateful graphs, human-in-the-loop) with Claude behind an `LLMProvider` port
- **Lake (prototype):** Parquet + DuckDB; production target S3 + Iceberg + Athena/BigQuery
- **Frontend:** Next.js + TypeScript + Tailwind (Phase 4)
- **Observability:** Langfuse (LLM traces/cost), OpenTelemetry, Sentry
- **Delivery:** Docker, GitHub Actions, deploy on Cloud Run or Fly.io

## Consequences
+ Rich AI ecosystem, fast iteration with agents, strong typing.
− Python needs care for latency; mitigated by async IO, timeouts and a lean critical path.

## Alternatives
Full TypeScript (Vercel AI SDK): faster to ship, less common for heavy financial backends.
