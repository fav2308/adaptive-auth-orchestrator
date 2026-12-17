# ADR-0030: Provider SLA catalog; timeouts from the contracted p99, checked against the budget
**Status:** Accepted · **Date:** 2026-12-17

## Context
Provider timeouts were fixed numbers in the configuration (device and bureau 150 ms, SIM
check 100 ms, factors 2 s), unrelated to any contract. At their worst, the decision's
sequential stages added up to more than its 300 ms p95 budget (PRD), and nothing checked
it. There was also no contract to measure the providers against, or to claim service credits
from. This repository is public and its providers are simulated, so there are no real
contracts.

## Decision
Product-owner answers (provider SLA plan): **A** synthetic reference numbers; **B-i** timeouts
from the contracted p99, capped by the budget; **C-i** report and alert only on a breach (no
automatic action); **D** estimate service credits in the report, never in the cost ledger.

Step 1 (this ADR's first part):
- **Versioned catalog** in `orchestrator/catalogs/slas/*.toml`, reviewed like code. A contract
  changes through a new file with a later `valid_from`, and a file is never edited once
  released. `synthetic-sla-2026-12` holds SYNTHETIC placeholders shaped like market contracts.
- **One contract per service.** Services: `device_lookup`, `bureau_check`, `sim_swap_check`,
  `face_enrollment`, `otp_whatsapp`, `otp_sms`, `face_biometrics`. Each contract has the
  provider, its availability, p95 and p99 latency, a minimum success rate (factors only:
  delivered OTP, face result), and credit tiers. A month below `availability_below` earns
  `credit_rate` of that month's spend with the provider for the service; the deepest tier
  that applies wins. The validation checks p95 ≤ p99, that tiers start at or below the
  contracted availability, and that a deeper shortfall earns a larger credit.
- **Timeouts = contracted p99** (`derive_timeouts`): each call waits for its own provider. The
  enricher now has separate timeouts for device, bureau, SIM check and face enrollment, and
  factors take the largest factor p99. `AAO_SLA_VERSION` pins a catalog; by default it is the
  latest one valid now. `AAO_PROVIDER_TIMEOUT_MS`, `AAO_SIM_CHECK_TIMEOUT_MS`,
  `AAO_FACE_ENROLLMENT_TIMEOUT_MS` and `AAO_FACTOR_TIMEOUT_MS` become optional overrides.
- **Budget check at startup.** `budget_stages` adds up the stages that run one after the other
  in a decision, at their worst:
  - enrichment (device, bureau and the scorer-v2 feature read, in parallel);
  - the Pix window;
  - the SIM check;
  - the face enrollment lookup;
  - the shadow policy;
  - a reserve for the decision's own computation (`AAO_DECISION_COMPUTE_RESERVE_MS`, 10 ms).

  If the sum is over `AAO_DECISION_TIMEOUT_MS` (300 ms), `build_runtime` raises
  `SlaBudgetError` and the process does not start. Synthetic defaults: 120 + 20 + 60 + 40 +
  50 + 10 = 300 ms.

Provider calls (step 2):
- Each OTP or face attempt records the call it made: `provider`, `provider_status` and
  `latency_ms` on `factor_attempt` (migration `0014`, all three or none, never on a fallback).
  A timeout is recorded as `timeout` with the time waited. The challenge audit entry now
  carries the consumption context.
- The lake gains `provider_calls`, one row per call, built from the audit entries:
  - decisions: device and bureau lookups (from `signals.providers`), the SIM check when the
    carrier was asked, and the face enrollment lookup;
  - a face enrollment lookup made only by the shadow policy counts once, with source `shadow`;
    a SIM check skipped in shadow is not a call;
  - challenges: dispatch and verify attempts, with the factor as the service.

SLA report (step 3): `python -m orchestrator.cli providers sla-report` reads `provider_calls`
and `cost_events` from the lake. It prints one line per month (UTC), provider and service:
- The contract is the one in force at the month's first call, or the one named with
  `--sla-version`. A provider not in the catalog shows "no contract".
- Availability is the share of `ok` calls; a timeout or an error is not available.
- p95/p99 cover calls that did not fail outright. A timeout counts with the time it waited.
- Timeout rate: the timeout is the contracted p99, so more than 1% of timeouts is a breach.
- Factors: the success rate (the same `ok` share) against `min_success_rate`.
- Estimated credit: the credit tier's rate for the month's availability, times that month's
  spend with the provider for the service (`cost_events`, item = service). It is an estimate
  to claim with the provider (D). It is never written to the cost ledger.
- Months with fewer than `--min-calls` calls (default 100) are shown but not judged: no
  breach, no credit. A tiny sample says nothing about a p99.
- Report and alert only (C-i): `--fail-on-breach` exits with code 2 for a scheduled job to
  alert on. Nothing changes routing or timeouts.

Calibration and load check (step 4):
- With `AAO_SIM_LATENCY_PROFILE=sla` (the `.env.example` default; tests keep `fixed`), each
  simulated service draws its latency from a profile calibrated on its contract. The profile
  is a piecewise linear quantile function with p95 and p99 at 90% of the contracted values
  and a maximum below the p99 timeout: a healthy provider with a margin. Draws are
  deterministic per key (ADR-0004). `AAO_SIM_LATENCY_SCALE` multiplies them to simulate slow
  providers. The OTP verify API is not per channel, so it follows the slower channel
  (`otp_sms`).
- `providers load-check` fires SYNTHETIC decisions through an in-memory runtime, with
  policy-v3 active and policy-v4 in shadow by default. It measures each decision as the client
  sees it. It passes when the p95 is under `AAO_DECISION_TIMEOUT_MS` with no failed decision,
  and exits with code 2 otherwise. It also counts degraded decisions and missing signals.
  Reference run: p95 about 140 ms. At 2.5 times slower providers, the p95 stays about the
  same, because timeouts cap each call, but 44% of decisions degrade. The budget holds; the
  cost is friction.
- Runbook: `docs/runbooks/provider-slas.md`.

## Consequences
+ Timeouts follow the contracts. A contract or a setting that cannot keep the 300 ms budget
  stops the deploy instead of degrading in production.
+ The catalog is the reference for measuring providers and claiming credits (`providers
  sla-report`).
− The report measures our side of each call: a provider's own statement may differ (network,
  our timeouts). Credits stay estimates until the provider agrees.
− The budget is a worst case: in practice stages rarely all hit their timeout together, so it
  is conservative. Freeing room means a better contract, a shorter shadow budget or a larger
  `AAO_DECISION_TIMEOUT_MS`, each one a visible decision.
− `.env` files with the old fixed timeouts (150/100 ms) are over budget and must drop them;
  `.env.example` now leaves them commented out.
− The load check runs in memory: it tests the code path against the contracts, not
  Postgres, Redis or the network of the target environment.
− Local Docker runs now wait for realistic factor latencies (OTP and face take about a
  second); `AAO_SIM_LATENCY_PROFILE=fixed` restores the old fixed ones.
− The catalog ships with the package (no Postgres table): changing a contract is a release.
