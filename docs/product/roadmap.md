# Roadmap (Now / Next / Later)

| Phase | Theme | Outcomes |
|---|---|---|
| **0 — Foundation (done)** | Repo, CI, Docker, docs | `make up` works; CI green; PRD, ADRs, data model |
| **1 — Decision core (done)** | Engine + simulators | Consumer-aware API, risk scorer, provider ports/simulators, audit + `cost_event`, idempotency |
| **2 — Factors & policy (done)** | Cost-aware selection | `price_catalog` versioned, factor catalog, step-up challenges, API keys, policy versioning with shadow mode, budgets, showback API |
| **3 — Lake, agents, evals (done)** | Learning and explainability | Synthetic lake (Parquet/DuckDB), feature store (Redis), backtests and rule tuning (ADR-0023..0034), LangGraph agents (explainer, case review, policy optimizer, pattern investigator), evals with fixed gates and a US$ 5 cap, optional Langfuse tracing, agent views in `/inspect` |
| **4 — Dashboard & prod** | Visibility and release | Next.js showback + case review UI, deploy, demo GIF, v0.1.0 |
| Later | Scale | Proportional shared-cost split, real provider adapters, ML scorer |
