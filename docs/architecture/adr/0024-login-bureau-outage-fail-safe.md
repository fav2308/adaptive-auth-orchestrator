# ADR-0024: On login, a bureau-only outage is not "degraded" (policy-v3)
**Status:** Accepted · **Date:** 2026-12-16

## Context
Rule 7 (fail-safe by event type) says a provider outage on login degrades the decision: the
policy's `on_degraded` path adds friction. A decision is degraded when its signal confidence is
below the use case's `min_confidence`. Confidence weights are device 0.6 and bureau 0.4, so:
- bureau down only → confidence 0.6;
- device down (with or without the bureau) → 0.4 or less.

With `policy-v1` every use case has `min_confidence` 0.7, so both outages degrade login.

After ADR-0023, about 1.35 pp of the 3.46% legitimate login friction came from provider
outages, most of them in a habitual context. The product goal is at most 3% (ADR-0023, E).

The bureau tells little about a login: login risk comes from the device and the context. The
device provider is what detects emulators, rooted phones and new devices, so its outage must
keep degrading login.

## Decision
Approved by the product owner (rule fine-tuning, block 1):
- New immutable policy `policy-v3`: a copy of `policy-v1` with login `min_confidence = 0.5`.
  Every other use case keeps 0.7.
- On login, a bureau-only outage (confidence 0.6) is **not** degraded. The scorer still adds
  `bureau_unavailable` points and the reason code `BUREAU_SIGNAL_UNAVAILABLE`, so the outage is
  visible in the decision, the audit trail and the lake. Nothing fails open silently.
- A device-provider outage (confidence ≤ 0.4) still degrades login.
- Pix, credit and profile change are unchanged. Security floors are unchanged.
- CLAUDE.md rule 7 records this exception.
- `policies seed` registers `policy-v3` as a draft. Moving it to shadow and then active follows
  the normal lifecycle, with `--approved-by` on each step (ADR-0016). Nothing is activated by
  this change.

## Consequences
- 14-day backtest (`docs/backtests/2026-12-16-rules-v3.md`), `rules-v3` scorer:
  - login friction 3.46% with `policy-v1` → **2.96% with `policy-v3`**, under the 3% goal;
  - interception unchanged (login fraud 89.29%, attacks 97.87%; overall fraud 97.91%,
    attacks 100%);
  - in one SIM-swap event during a bureau outage, the factor asked changed from WhatsApp OTP to
    the transactional password, because the score band applied instead of `on_degraded`.
- The margin is thin (0.04 pp) and depends on SYNTHETIC outage rates (1% device, 0.5% bureau).
  Real provider SLAs may move it either way.
- If the confidence weights change, this threshold must be reviewed: 0.5 separates the two
  outages only because the weights are 0.6 and 0.4.
