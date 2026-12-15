# ADR-0005: Decision core design (scorer, policy, floors, factor selection)
**Status:** Proposed (Phase 1) · **Date:** 2026-12-15

## Context
Phase 1 implements the deterministic critical path required by ADR-0002 (PRD FR-2 to FR-5,
FR-11, FR-13). We need it explainable, reproducible and impossible to weaken by configuration.

## Decision
1. **Layers.** A new `application/` layer orchestrates pure `domain/` logic and `ports/`. It is
   the only place that sequences I/O. `api/` stays thin. `bootstrap.py` is the composition root.
2. **Enrichment.** Providers are called in parallel, each with its own timeout. A failure or
   timeout leaves that signal missing, records a `ProviderOutcome` and lowers `confidence`
   (weights: device 0.6, bureau 0.4). A missing signal adds risk points. It never fails the request.
3. **Scorer `rules-v1`.** Additive, capped at 100, one reason code per rule that fired. The
   weights are a versioned `ScoringRules` model. The assessment stores `signals_snapshot` and
   `scorer_version`, so any decision can be recomputed.
4. **Policy `policy-v1`.** It is evaluated in a fixed order: score band, then high-value rule,
   then fail-safe when degraded (the stricter outcome wins), then **security floor last**.
   Strictness: `allow < step_up(LOW < SUBSTANTIAL < HIGH) < manual_review < deny`.
5. **Security floors** live in code (`SECURITY_FLOORS`), outside any `Policy`. Floors can only
   raise the result, so no policy, including future consumer overrides, can lower them (FR-11).
6. **Factor selection.** Among available factors with `assurance >= required`, pick the one with
   the lowest expected cost per success (`unit_cost / success_rate`). Ties go to lower friction,
   then higher success rate, then the name. If no factor is eligible, the decision fails safe:
   `deny`, or `manual_review` for credit. It is never `allow`.
7. **Billing.** Enrichment is billed at decision time for `ok` and `timeout` calls (the request
   reached the provider), not for `error`. The **factor** is billed when the challenge happens
   (`factor_attempt`, Phase 2). The decision audit stores the expected factor cost.

All weights, thresholds, prices and floors are **synthetic placeholders** pending calibration.

## Consequences
+ Every decision is explainable (reason codes) and reproducible (snapshot + versions).
+ An outage can only add friction or block. It never silently allows (CLAUDE.md rule 7).
− With a `LOW` floor, a Pix is never frictionless (it always asks at least for the transactional
  password). **Confirmed by the product owner on 2026-12-15**: the security floor takes precedence
  over PRD goal 1 for Pix.
− A rule-based scorer is not competitive with commercial fraud models (a PRD non-goal).

## Alternatives
- Policy as an ordered rule list (first match wins): harder to guarantee that floors and
  fail-safe are never bypassed.
- Bill nothing on timeout: under-attributes cost and widens the invoice reconciliation gap.
