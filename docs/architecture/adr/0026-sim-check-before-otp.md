# ADR-0026: Carrier SIM check before an OTP (policy-v4)
**Status:** Accepted · **Date:** 2026-12-16

## Context
The attack matrix (ADR-0025) showed that SIM swap was the second largest loss: 16.1% of its
fraud events stopped, R$ 152k of fraud value through a defeated factor. Most were stepped up
with WhatsApp OTP, which the attacker receives once the number is on their SIM.

A SIM swap at the carrier changes nothing in the bank: the registered number is the same, now
in the attacker's hands. Only the carrier knows that the SIM changed. Carriers sell that answer
("when did the SIM behind this number last change?").

## Decision
Product-owner decision E (rule fine-tuning, block 2), with the details approved in the plan:
- New port `SimSwapProvider` with a deterministic simulator (`sim-swap-sim`). It is called
  **only when the chosen factor is an OTP** (SMS or WhatsApp), so most decisions never pay it.
- The rule is part of the policy: `[sim_check] max_days = 7`. It is in the new `policy-v4`
  (`policy-v3` plus this rule). Earlier policies have no SIM check.
- If the SIM changed in the last 7 days, OTP is ruled out and the next eligible factor is chosen.
  The reason code is `SIM_CHANGED_RECENTLY`.
- **Fail safe:** if the carrier does not answer (error or timeout), OTP is also ruled out, with
  `SIM_CHECK_UNAVAILABLE`. If no factor is left, the use case's fail-safe outcome applies with
  `NO_ELIGIBLE_FACTOR`. It never fails open.
- The call runs after enrichment, inside the same decision budget, with its own timeout
  (`AAO_SIM_CHECK_TIMEOUT_MS`, 100 ms).
- Cost: billed only when the carrier answers, attributed to the consumer that triggered the
  event (ADR-0003). Its SYNTHETIC price is its own version, `synthetic-sim-2026-12`
  (R$ 0.04), so `synthetic-2026-12` stays immutable.
- Audit: the decision entry records the check (`sim_check`: status, days since change, factors
  ruled out). The lake export adds `sim_check_status` and `sim_days_since_change` to
  `decisions`.
- Synthetic lake `synthetic-lake-v4`: each event carries what the carrier would answer
  (`sim_days_since_change`, `sim_check_up`). The values are hashed, not drawn, so every other
  column is identical to `synthetic-lake-v3`. SIM-swap events show a change 0 to 1 day before;
  0.4% of other events show a change in the last 30 days; the carrier does not answer 0.5% of
  the time (SYNTHETIC rates).
- `content_hash` leaves the new policy field out when it is unset, so policies registered
  before it keep their hash.

## Consequences
- 14-day backtest (`docs/backtests/2026-12-16-sim-check.md`), `rules-v3`, `policy-v3` →
  `policy-v4`:
  - SIM swap: events stopped 10 → 39 of 62, attacks stopped 6 → 10 of 10, value not stopped
    R$ 152,029.19 → R$ 0;
  - overall: fraud stopped 47.21% → 53.95%, value not stopped R$ 394,950.83 → R$ 242,921.64;
  - 22 legitimate step-ups move from WhatsApp OTP to biometrics in 14 days;
  - cost per 1k events +R$ 2.93 (R$ 181 of SIM checks and R$ 31 of factors in 14 days).
- The SIM swap events still not stopped are logins asked for the transactional password,
  which a SIM swapper defeats, or allowed logins with no value at stake.
- Rows of older lakes have no carrier answer and read as "no change on record": a backtest
  on them understates the rule. Exported production decisions only have an answer when a
  check ran.
- `policy-v4` also takes the next block 2 steps (biometrics on profile change with OTP
  suspension, and the new-account Pix limit) before it is registered anywhere; merge those
  PRs together, or seed only after the last one.
