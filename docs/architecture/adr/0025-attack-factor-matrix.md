# ADR-0025: Attack x factor matrix; a fraud is stopped only by a factor that resists it
**Status:** Accepted · **Date:** 2026-12-16

## Context
The backtest (ADR-0017) counted a fraud as intercepted as soon as it was not simply allowed.
Every step-up counted, whatever factor was asked. That hides the attacks where the attacker
passes the challenge:
- in a SIM swap, the attacker receives the SMS OTP and re-registers WhatsApp on the new SIM;
- in the fake-call-center scam, the victim reads the OTP to the attacker;
- a mule account is run by its owner, who has the password, the phone and the face.

## Decision
Product-owner decisions (rule fine-tuning, block 2):
- **A.** Matrix v1 (`attack-matrix-v1`, `domain/attack_matrix.py`):

  | Attack | Password | SMS OTP | WhatsApp OTP | Face biometrics |
  |---|---|---|---|---|
  | account_takeover | defeated | defeated | defeated | resists |
  | sim_swap | defeated | defeated | defeated | resists |
  | mule_account | defeated | defeated | defeated | defeated |
  | credit_abuse | defeated | defeated | defeated | defeated |

  - OTP is defeated in a takeover: the fake-call-center scam is common.
  - Biometrics is defeated in credit abuse because onboarding has no face-bureau check yet. When
    onboarding compares the face with the document and checks it against other CPFs, a v2 of
    the matrix can make biometrics resist there. Onboarding is out of scope for now.
- **D.** Binary: a factor resists an attack or it does not. Probabilities would be invented
  until there is real data (disputes, chargebacks). An attack that is not in the matrix
  defeats every factor (fail safe).
- The backtest reports both views. **Stopped**: denied, reviewed, or stepped up with a factor
  that resists the attack; also `attacks_stopped` and `fraud_value_unstopped_brl` (allowed plus
  stepped up with a defeated factor). **Challenged or blocked**: the previous metric, unchanged.
- The policy optimizer's gate (ADR-0022) also refuses a draft whose stop rates drop or whose
  value not stopped grows.
- This changes no decision. B (exclude defeated factors when signals suggest an attack),
  C (new-account Pix limit with manual review) and E (SIM-change check) come next.

## Consequences
- In the 14-day backtest (`docs/backtests/2026-12-16-attack-matrix.md`), `rules-v3` +
  `policy-v3` stops 47.21% of fraud events, against 97.91% challenged or blocked. R$ 394,950.83
  of fraud value is not stopped, mostly in mule accounts (R$ 220k) and SIM swaps (R$ 152k).
- The matrix applies to labeled data only. In production the engine does not know the attack;
  steps B, C and E act on signals.
- Saved reports from before this ADR still load: the new fields default to zero.
