# Roadmap (Now / Next / Later)

| Phase | Theme | Outcomes |
|---|---|---|
| **0 — Foundation (done)** | Repo, CI, Docker, docs | `make up` works; CI green; PRD, ADRs, data model |
| **1 — Decision core (done)** | Engine + simulators | Consumer-aware API, risk scorer, provider ports/simulators, audit + `cost_event`, idempotency |
| **2 — Factors & policy (done)** | Cost-aware selection | `price_catalog` versioned, factor catalog, step-up challenges, API keys, policy versioning with shadow mode, budgets, showback API |
| **3 — Lake, agents, evals (done)** | Learning and explainability | Synthetic lake (Parquet/DuckDB), feature store (Redis), backtests and rule tuning (ADR-0023..0034), LangGraph agents (explainer, case review, policy optimizer, pattern investigator), evals with fixed gates and a US$ 5 cap, optional Langfuse tracing, agent views in `/inspect` |
| **4 — Dashboard & prod (done)** | Visibility and release | Operator dashboard (Next.js BFF, pt-BR/en-US, analyst and FinOps roles): review desk with case context, decision explorer and trace, overview metrics, cost explorer with forecast, read-only policy viewer, guided tour; customer search by CPF (sealed, blind index); images on GHCR and a self-hosted compose; demo GIFs; v0.1.0 |
| **5 — Simulated bank app (now)** | Signals from a real-looking app | React Native + Expo bank app (iOS and Android, Expo Go) for 5 synthetic customers: login with device binding, balance, Pix end to end (allow, step-up OTP or face, deny, review); derived on-device signals (typing cadence, coarse geohash, salted Wi-Fi hash, device flags) and a marked demo scenario panel; a simulated bank backend as consumer `bank-app`; shadow scorer `rules-v4` with a per-customer cadence baseline; app signals in the dashboard case and trace; scripted demo (account takeover, SIM swap, mule); v0.2.0 (ADR-0052) |
| Later | Scale | Proportional shared-cost split, real provider adapters, ML scorer |
