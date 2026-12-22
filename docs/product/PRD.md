# PRD — Adaptive Auth Orchestrator

**Status:** Draft v0.2 · **Owner:** Product (you) · **Last update:** 2026-12-22

## 1. Problem
Static authentication policies force a trade-off between friction, cost and fraud. Today every
journey (login, Pix, credit request, profile change) pays for factors it may not need, and the
platform cost is concentrated in one cost center, so consumers have no incentive or visibility to
optimize.

## 2. Goals
1. Maximize **frictionless authentication** when risk is low.
2. Apply the **right challenge** when risk is elevated, selected by assurance level, cost and friction.
3. **Reduce authentication cost** vs. a static policy without lowering the security floor.
4. Make cost **visible and chargeable per consumer / cost center** (showback → chargeback).
5. Provide a **fully auditable** decision trail.

## 3. Non-goals (v1)
- Building a fraud model competitive with commercial vendors (prototype uses an explainable scorer).
- Replacing identity providers; the orchestrator decides *which factor*, providers execute.
- Real provider integrations in the public repo (simulators only; plug-in path documented).

## 4. Personas
| Persona | Need |
|---|---|
| **End user** | Fast, low-friction access; challenged only when it makes sense |
| **Journey owner (consumer)** | Predictable cost and conversion for their product (cards, Pix, onboarding) |
| **Fraud/risk analyst** | Understand decisions, review cases, tune policies safely |
| **FinOps / Finance** | Cost per cost center, budgets, reconciliation with provider invoices |
| **Platform owner** | Reliability, latency, safe rollout of policy changes |

## 5. Scope (use cases)
`login`, `pix`, `credit_request`, `profile_change` (each with its own security floor).
Signals: device fingerprint (Incognia-like), bureau/KYC data, behavioral features from the lake.
Factors: transactional password, OTP (SMS / WhatsApp), facial biometrics, passive/frictionless.

## 6. Functional requirements
| ID | Requirement |
|---|---|
| FR-1 | Every request includes `consumer_id`, `cost_center`, `business_unit`, `use_case`; unregistered consumers are rejected |
| FR-2 | Parallel enrichment with per-provider timeout; degraded signals lower confidence, not availability |
| FR-3 | Risk score with reason codes, deterministic and reproducible |
| FR-4 | Versioned policy engine: `allow`, `step_up(factor)`, `deny`, `manual_review` |
| FR-5 | Factor selection by assurance level, cost, friction and expected success rate |
| FR-6 | Idempotency key on decision and challenge endpoints |
| FR-7 | Append-only audit trail for every decision and factor attempt |
| FR-8 | `cost_event` per factor attempt and per enrichment call, frozen price + `price_version`, attributed to **the consumer that triggered it** |
| FR-9 | Showback API/report: cost by cost center × factor × period, CSV export |
| FR-10 | Monthly budget per cost center with alerts at 80% and 100%; reaching the budget is recorded and flagged but never changes a decision (product decision C, ADR-0012) |
| FR-11 | Security floor per `use_case` cannot be lowered by a consumer policy |
| FR-12 | Out-of-band agents: decision explainer, case review (human-in-the-loop), policy optimizer (backtest + approval), pattern investigator |
| FR-13 | Fail-safe matrix by use case when providers fail |

## 7. Non-functional requirements
- Decision latency **p95 ≤ 300 ms**, availability target 99.9%.
- LGPD: mask personal data before LLM calls; no raw biometrics stored. The CPF a consumer may
  send with a decision is stored only sealed, with a blind index for search, and shown masked
  (ADR-0051).
- Reproducibility: any decision can be re-evaluated with its stored inputs + policy version.
- Test suite fully deterministic (mocks); AI quality in separate evals.

## 7a. Phase 5: simulated bank app (v0.2)
Decisions by the PM on 2026-12-22; architecture in
[ADR-0052](../architecture/adr/0052-simulated-bank-app-and-device-signals.md) (Proposed).

**Goal.** Show the orchestrator working as if it were integrated into a real Brazilian bank
app: real phone sensors feed derived signals, and every login, device binding and Pix gets a
decision that the analyst can follow in the dashboard.

**Users.**
| User | Need |
|---|---|
| The PM, demoing | Run a believable bank app on a phone and trigger attack scenarios on demand |
| Fraud/risk analyst | See the app's signals, the scenario flag and the shadow score in the case and the trace |
| End user (synthetic customer) | Log in, see the balance, send a Pix, and be challenged only when it makes sense |

**Scope (v0.2).**
- React Native + Expo app for iOS and Android, run through Expo Go.
- 5 SYNTHETIC customers with password and device binding; balance and Pix.
- Hybrid sensors: only derived signals leave the phone (typing and touch cadence statistics,
  a coarse geohash, a salted Wi-Fi hash, device flags). Never raw coordinates, SSID/BSSID,
  keystrokes or typed content.
- A demo scenario panel (travel, new Wi-Fi, SIM swap, Pix burst, new device), visibly marked;
  scenario events are never used to train or tune rules.
- A simulated bank backend between the app and the orchestrator, calling it as consumer
  `bank-app` with its own synthetic cost center. The orchestrator key never ships in the app.
- New rules for the app signals run in shadow (scorer `rules-v4`) and decide only after a
  backtest and PM approval. Behavioral biometrics = a per-customer statistical baseline.

**Non-goals (v0.2).**
- Store publishing (App Store, Play Store) or standalone builds.
- Real onboarding or KYC (account opening is simulated, with SYNTHETIC identities only),
  real accounts or real money movement.
- ML models for behavioral biometrics.
- The new app signals changing the active decision before the PM approves the backtest.
- Any real personal data: everything in the repository stays synthetic.

## 8. Success metrics
See [metrics.md](metrics.md). North Star: **secured authentications per BRL spent at constant fraud loss**.

## 9. Key decisions
- No LLM in critical path → [ADR-0002](../architecture/adr/0002-no-llm-in-critical-path.md)
- Cost attributed to the consumer that triggered the call → [ADR-0003](../architecture/adr/0003-cost-attribution.md)

## 10. Risks
| Risk | Mitigation |
|---|---|
| Cost pressure leads a consumer to weaken security | Non-overridable floor per use case (FR-11) |
| Provider outage | Timeouts, fail-safe matrix, degradation by use case |
| Bad policy rollout | Versioning, backtests, shadow mode, human approval |
| Synthetic data hides real-world behavior | Declared limitation; ADR on how to plug real data |

## 11. Open questions
- Proportional split of shared enrichment cost (future ADR)
- Chargeback vs. showback timing with Finance
