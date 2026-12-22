# Architecture Decision Records
Short, immutable-once-accepted records. New decision supersedes old via a new ADR.
Template: Context · Decision · Consequences · Alternatives.

| # | Title | Status |
|---|---|---|
| 0001 | Technology stack | Accepted |
| 0002 | No LLM in the critical decision path | Accepted |
| 0003 | Cost attribution to the triggering consumer | Accepted |
| 0004 | Ports & adapters with simulators and synthetic data | Accepted |
| 0005 | Decision core design (scorer, policy, floors, factor selection) | Accepted |
| 0006 | Append-only persistence and idempotency | Accepted |
| 0007 | Local inspection page before the Phase 4 dashboard | Accepted |
| 0008 | Step-up challenges as append-only attempts | Accepted |
| 0009 | Versioned catalogs as reviewed files, served from memory | Accepted |
| 0010 | Per-consumer API keys; the credential decides the consumer | Accepted |
| 0011 | Policy lifecycle (draft → shadow → active) and shadow evaluation | Accepted |
| 0012 | Monthly budgets per cost center and showback | Accepted |
| 0013 | Synthetic lake (Parquet + DuckDB) with ground-truth labels | Accepted |
| 0014 | Incremental lake export driven by the audit chain | Accepted |
| 0015 | Behavioral feature store (lake → Redis), versioned and point-in-time | Accepted |
| 0016 | Scorer v2 (rules + behavioral features) in shadow | Accepted |
| 0017 | Backtest engine over the labeled lake | Accepted |
| 0018 | LLM port, personal-data masking and LLM cost metering | Accepted |
| 0019 | Agent runtime (LangGraph), per-run limits, append-only runs and proposals | Accepted |
| 0020 | Decision explainer: faithful, cached, internal only | Accepted |
| 0021 | Case review with a human in the loop; verdicts as labels | Accepted |
| 0022 | Policy optimizer: bounded diffs, backtested, submitted as drafts only | Accepted |
| 0023 | Habitual context lowers login risk (scorer v3, features-v2) | Accepted |
| 0024 | On login, a bureau-only outage is not "degraded" (policy-v3) | Accepted |
| 0025 | Attack x factor matrix; a fraud is stopped only by a factor that resists it | Accepted |
| 0026 | Carrier SIM check before an OTP (policy-v4) | Accepted |
| 0027 | Face on every profile change; a failed face suspends OTP (policy-v4) | Accepted |
| 0028 | New-account Pix limit with manual review (policy-v4) | Accepted |
| 0029 | Shadow policy runs the full decision path, without side effects | Accepted |
| 0030 | Provider SLA catalog; timeouts from the contracted p99, checked against the budget | Accepted |
| 0031 | Face bureau; matrix v2 makes face resist credit abuse when the enrollment was checked | Accepted |
| 0032 | A new account must have a bureau-checked face | Accepted |
| 0033 | Legitimate new accounts in the synthetic lake | Accepted |
| 0034 | A held Pix has a review deadline; past it, the Pix is denied | Accepted |
| 0035 | Pattern investigator: fixed detectors find, the model only explains | Accepted |
| 0036 | Agent evals: a seeded synthetic lake, fixed gates and a US$ 5 cap per run | Accepted |
| 0037 | LLM tracing to a self-hosted Langfuse: optional, masked text only, 30 days | Accepted |
| 0038 | Operator access for the dashboard: keys with a role, separate from consumers | Accepted |
| 0039 | Operator API (`/ops`): FinOps view of every cost center and the review desk | Accepted |
| 0040 | Operator dashboard: Next.js as a BFF, pt-BR/en-US toggle, one role per instance | Accepted |
| 0041 | Guided tour per role, "How it works" panels and a glossary in the dashboard | Accepted |
| 0042 | Dashboard design system: tokens for dark and light, an app shell, self-hosted fonts | Accepted |
| 0043 | Command palette and keyboard shortcuts in the dashboard | Accepted |
| 0044 | Case context on the review desk: score breakdown and the subject's history | Accepted |
| 0045 | Decision explorer and trace, with time and cost per step | Accepted |
| 0046 | Overview metrics per role and the North Star | Accepted |
| 0047 | Cost explorer: daily series, forecast per cost center, cost per item | Accepted |
| 0048 | Read-only policy viewer | Accepted |
| 0049 | Tour v2 for the redesigned screens, and an accessibility gate in CI | Accepted |
| 0050 | Publish images to GHCR on a tag, and a self-hosted compose | Accepted |
| 0051 | CPF sealed with a blind index, to find a customer's cases | Accepted |
| 0052 | Simulated bank app, bank backend and derived device signals | Proposed |
