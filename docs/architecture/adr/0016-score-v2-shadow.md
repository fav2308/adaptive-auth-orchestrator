# ADR-0016: Scorer v2 (rules + behavioral features) in shadow
**Status:** Accepted · **Date:** 2026-12-16

## Context
Step 3 built the behavioral feature store (ADR-0015). Product decision Q6 of the Phase 3 plan:
the new score runs **in shadow only** until the backtest (step 5) shows it is better. The
decision path keeps its p95 < 300 ms budget and stays deterministic (ADR-0002).

## Decision
1. **`rules-v2`** (`domain/scoring_v2.py`) = the v1 rules, unchanged and with the same weights,
   **plus** behavioral rules over `features-v1`, capped at 100. Every point has a reason code.
   Pure and deterministic: the audit entry keeps the exact features read, so v2 can be
   recomputed. Weights are SYNTHETIC placeholders; step 5 measures and tunes them.
   - Subject: `VELOCITY_24H`, `MANY_DEVICES_30D`, `NEW_DEVICES_7D`; Pix only: `PIX_BURST_24H`,
     `PIX_ABOVE_P95` (amount above 3 × the 90-day p95, with at least 5 Pix of history),
     `PIX_FIRST_TIME`; `PROFILE_CHANGES_7D` on profile changes; `CREDIT_REQUESTS_7D` on credit.
   - Device: `DEVICE_SHARED_30D` (device farm), `DEVICE_CREDIT_7D` on credit.
2. **Unknown is not safe** (ADR-0015 §6): store error, timeout or features of another
   feature-set version → `FEATURES_UNAVAILABLE`; no history in the lookback →
   `SUBJECT_NO_HISTORY` / `DEVICE_NO_HISTORY`. All add points; none subtract.
3. **Where it runs**: in `DecisionService`, only when a feature store is configured
   (`AAO_SHADOW_SCORING=true`, Redis at `AAO_REDIS_URL`; off by default). The read of subject
   and device features starts **concurrently with enrichment** under
   `AAO_FEATURE_TIMEOUT_MS` (20 ms), so it adds no latency in the normal case and at most the
   remaining timeout otherwise. If enrichment fails, the read is cancelled.
4. **What it may change: nothing.** v2 is evaluated against the **active** policy (with the
   consumer override) and written to the audit entry as `shadow_score`: scorer and feature-set
   versions, `features_available`, the subject and device features read, score, reason codes,
   outcome, required assurance and `diverges` (vs. the active decision). The response, the cost
   ledger and the challenge come from v1 only. Any error in v2 is logged and recorded as
   `{"scorer_version", "error"}`; it never fails the decision (same rule as the shadow policy,
   ADR-0011).
5. **Visibility**: lake `decisions` gets `shadow_scorer_version`, `shadow_features_available`,
   `shadow_score`, `shadow_score_reason_codes`, `shadow_score_outcome`,
   `shadow_score_required_assurance`, `shadow_score_diverges` (older files read as null);
   `/inspect` shows v2 under the v1 score.

## Consequences
+ Real divergence data accumulates in the audit trail and the lake before anyone activates v2.
+ The shadow policy (ADR-0011) and the shadow scorer are independent: one compares policies on
  the v1 score, the other compares scores on the active policy.
− One extra Redis round trip per decision (two GETs, concurrent) when enabled.
− Features describe `as_of` (last materialization), not the decision instant: recent bursts are
  missed until the next `make features`. The audit records `as_of` with each feature.
− Placeholder weights: on the synthetic lake v2 flags the device farm and credit abuse, but at
  these thresholds misses a single-device account takeover and a mule whose burst is older than
  24 h. Tuning is step 5's job, with the backtest, not a guess here.

## Alternatives
- Replace v1 directly: violates Q6 and has no evidence yet.
- Read features after enrichment: simpler, but adds the Redis latency to every decision.
- A separate offline job scoring v2 from the lake only: no online latency, but no evidence that
  the online read path works within budget; the backtest (step 5) covers the offline side.
