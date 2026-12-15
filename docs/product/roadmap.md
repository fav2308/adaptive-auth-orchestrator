# Roadmap (Now / Next / Later)

| Phase | Theme | Outcomes |
|---|---|---|
| **0 — Foundation (done)** | Repo, CI, Docker, docs | `make up` works; CI green; PRD, ADRs, data model |
| **1 — Decision core (in review)** | Engine + simulators | Consumer-aware API, risk scorer, provider ports/simulators, audit + `cost_event`, idempotency |
| **2 — Factors & policy** | Cost-aware selection | `price_catalog` versioned, factor catalog, policy versioning, security floors, budgets |
| **3 — Lake, agents, evals** | Learning and explainability | Synthetic lake (Parquet/DuckDB), feature store (Redis), LangGraph agents, evals, Langfuse |
| **4 — Dashboard & prod** | Visibility and release | Next.js showback + case review UI, deploy, demo GIF, v0.1.0 |
| Later | Scale | Proportional shared-cost split, real provider adapters, shadow mode, ML scorer |
