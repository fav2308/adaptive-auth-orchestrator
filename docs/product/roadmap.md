# Roadmap (Now / Next / Later)

| Phase | Theme | Outcomes |
|---|---|---|
| **0 — Foundation (done)** | Repo, CI, Docker, docs | `make up` works; CI green; PRD, ADRs, data model |
| **1 — Decision core (done)** | Engine + simulators | Consumer-aware API, risk scorer, provider ports/simulators, audit + `cost_event`, idempotency |
| **2 — Factors & policy (done)** | Cost-aware selection | `price_catalog` versioned, factor catalog, step-up challenges, API keys, policy versioning with shadow mode, budgets, showback API |
| **3 — Lake, agents, evals** | Learning and explainability | Synthetic lake (Parquet/DuckDB), feature store (Redis), LangGraph agents, evals, Langfuse |
| **4 — Dashboard & prod** | Visibility and release | Next.js showback + case review UI, deploy, demo GIF, v0.1.0 |
| Later | Scale | Proportional shared-cost split, real provider adapters, ML scorer |
