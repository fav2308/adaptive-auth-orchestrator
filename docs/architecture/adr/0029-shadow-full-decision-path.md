# ADR-0029: Shadow policy runs the full decision path, without side effects
**Status:** Accepted · **Date:** 2026-12-17 · **Amends:** ADR-0011 (point 3 and its last consequence)

## Context
ADR-0011 shadows a candidate policy by comparing only `outcome` and `required_assurance`.
`policy-v4` (ADR-0026 to ADR-0028) changes the decision *after* that point: the factor
(SIM check, OTP suspension, face on profile change), a manual review without an enrolled face
and the new-account Pix limit. A shadow that stops at the score bands would show none of it,
so it could not tell the team what v4 really does on production traffic before activation.

## Decision
Shadow plan for `policy-v4`, approved by the product owner ("Vamos conforme o recomendado"):
- **One code path.** `DecisionService._apply` finalizes the policy result (factor selection)
  and applies the policy's rules in the same order for the active and the shadow policy:
  Pix limit, OTP suspension, SIM check, face enrollment. The shadow runs it with `live=False`.
- **No side effects, ever.** The shadow never opens a challenge, never writes a cost event,
  never counts a Pix in the rolling window and never writes an OTP suspension. Its result
  goes only to the `shadow` section of the decision's audit entry.
- **Shared lookups.** Per event, each read is made at most once and reused (`_Lookups`):
  the Pix window total, the OTP suspension state and the face enrollment (both free reads).
- **The SIM check is never paid for the shadow** (product-owner answer A-i). If the active
  decision asked the carrier, the shadow reuses that answer. If not, the shadow assumes the
  SIM unchanged and records `sim_check: {"status": "skipped_in_shadow", "max_days": …}`, so
  the report can count those decisions apart.
- **Own budget.** The whole shadow path runs under `AAO_SHADOW_TIMEOUT_MS` (50 ms). Any error
  or timeout is recorded as `{"policy_version", "error"}` and never changes the decision.
- **Audit shape.** `shadow: {policy_version, outcome, required_assurance, selected_factor,
  reason_codes, diverges, divergence, pix_limit, otp_suspended, sim_check, face_enrollment}`.
  `reason_codes` are the shadow's final codes; `divergence` lists which of `outcome`,
  `required_assurance` and `selected_factor` differ from the active decision.
- **Divergence kind** (`domain/shadow.py`, step 2): `none`, `stricter` (stricter outcome or
  higher assurance), `more_permissive` (the reverse), `factor` (same outcome and assurance,
  another factor) or `error` (the shadow failed). It is derived from the audit payload, so
  shadows audited before this ADR classify too (without the factor). The lake `decisions`
  table gets `shadow_required_assurance`, `shadow_selected_factor`, `shadow_reason_codes`,
  `shadow_divergence_kind`, `shadow_error`, `shadow_sim_check_status` and
  `shadow_pix_limit_reason` (older files read as null); `/inspect` shows the shadow factor,
  the kind (a more permissive one or an error in red) and the shadow codes on hover.
- **Rollout (plan B-i):** activate `policy-v3`, then put `policy-v4` in shadow against it.
- **Promotion criteria (plan C)**, checked by the shadow report:
  1. at least 14 days in shadow;
  2. the manual reviews the shadow adds fit the review team's capacity: **40 reviews per
     day** (product-owner answer, 2026-12-17; `--review-capacity`). Counted conservatively: every decision the shadow sends to review and
     the active policy does not (Pix limit and no enrolled face), averaged over the window;
     the peak day is shown too;
  3. p95 decision latency stays under 300 ms with the shadow running;
  4. no divergence toward a decision more permissive than the active one;
  5. the shadow fails (error or timeout) on less than 1% of the decisions (product-owner
     answer, 2026-12-17): a failed shadow decision is a decision v4 was not judged on.
- **Shadow report (step 3):** `policies shadow-report --lake <dir> --review-capacity <n>`
  reads the exported lake (`lake export`), for the latest shadowed version or `--version`.
  It shows the divergence kinds by use case, the added reviews and their reasons, the
  estimated factor cost of both policies (the shadow's estimate is in its audit section,
  `estimated_factor_cost_brl`; lake `shadow_estimated_factor_cost_brl`), latency, the SIM
  checks skipped in shadow, the shadow errors and the first more permissive events, then
  each criterion as pass or FAIL. Markdown, plus `--json`. It never promotes: activation
  stays `policies activate --approved-by`.

- **Runbook (step 4):** `docs/runbooks/shadow-policy-v4.md` (prepare, activate v3, shadow
  v4, demo traffic, daily monitoring, criteria, promotion, rollback), tested end to end in
  `tests/integration/test_shadow_rollout.py`; `make shadow-report REVIEW_CAPACITY=<n>`.

## Consequences
+ The shadow shows the factor, reviews and holds v4 would produce, at no provider cost.
+ The same code decides and shadows, so a promoted policy behaves as it did in shadow, except
  for the SIM checks it skipped (counted).
− With a shadow, a decision can take up to `AAO_SHADOW_TIMEOUT_MS` longer (only the reads the
  active decision did not make: Pix window, suspensions, face enrollment).
− A SIM swap the active policy did not check is not seen by the shadow: the shadow is
  optimistic about OTP there, which the report must state.
