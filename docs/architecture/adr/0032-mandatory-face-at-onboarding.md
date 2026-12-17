# ADR-0032: A new account must have a bureau-checked face
**Status:** Accepted · **Date:** 2026-12-17

## Context
ADR-0031 assumed that onboarding enrolls the face and, since the face bureau joined, checks it
against the bureau (answer A-i). It did not say what the orchestrator does when the enrollment
lookup contradicts that for an account opened since then. The product owner made it a rule:
a new account mandatorily enrolled its face at onboarding.

## Decision
Product-owner answers (2026-12-17):
- **A-i. A new account** is one opened since onboarding started enrolling the face checked
  against the face bureau. That go-live is `AAO_FACE_ONBOARDING_SINCE`, SYNTHETIC 2026-12-17,
  the bureau's go-live (`None` turns the check off). The opening date is the decision time minus
  the bureau's account age.
- **B-i. A contradicting lookup is an inconsistency**, an onboarding failure or fraud, with the
  reason code `NEW_ACCOUNT_FACE_INCONSISTENT`:
  - **no enrolled face:** manual review, and **no bureau selfie** (ADR-0031 C), which would let
    someone enroll a face on a fresh account;
  - **an enrolled face not checked against the bureau:** no face instead of review on credit
    (ADR-0031 F); the review stays and says why. On a profile change the face challenge still
    decides.
- **C-i. No inference from the account's age.** If the lookup does not answer, the usual rules
  apply: the face challenge or the review stays, never a face assumed from the age. An unknown
  age (bureau down) is not a new account, so it is never an inconsistency either.
- **D-i.** The SYNTHETIC generator models face enrollment: every new account has a
  bureau-checked face, and 5% of older accounts have none, so the bureau selfie can be measured
  in the backtest (implemented in a second change, below).

Implementation:
- `domain/face_onboarding.py` is pure: `is_new_account`, `inconsistent`, the decisions and the
  reason code.
- The decision service checks it wherever the enrollment is looked up: the face enrollment
  rule (ADR-0027) and face instead of review (ADR-0031). It records a `face_onboarding` audit
  section (`since`, `new_account`, `inconsistent`); the shadow path does the same.
- The rule is not in a policy file. It is a fact about onboarding, not a threshold, and it
  holds whatever policy is active. It only adds reviews: under `policy-v4`, a new account
  without a face already went to review, and now it says why.

Implementation of D-i (backtest):
- `synthetic-lake-v5` adds `face_enrolled` to each event. An account opened on or after
  `LakeConfig.face_onboarding_since` (2026-12-17, as in the configuration) always has a face.
  An older one has none with `no_face_rate` (5%, SYNTHETIC). The rate is decided by a hash of
  the subject, not drawn, so every other column stays as in `synthetic-lake-v4`. Lakes without
  the column read as "enrolled", as every backtest assumed before.
- The backtester applies the face enrollment rule (ADR-0027) and the bureau selfie (ADR-0031 C)
  as the decision service does. A subject has a face if the lake says so, if the account is
  bureau-checked (opened since `--face-bureau-since`: a new account always has a face), or if a
  bureau selfie enrolled it earlier in the same replay. A selfie is simulated like face 1:1:
  the attacker fails it when the matrix says it resists; anyone else fails it for good only
  if all 3 attempts fail (success 0.97 each). A pass enrolls a bureau-checked face. A failure
  goes to manual review and leaves OTP alone (only face 1:1 suspends it).
- New metrics: reviews for no enrolled face, bureau selfies (all and legitimate) and selfies
  failed for good.
- `attack-matrix-v3` judges the selfie, and the backtest uses it by default. It is v2 plus one
  entry: a mule account also defeats the bureau selfie, because its owner cooperates (v1:
  "every factor passes"). Under v1 and v2 the selfie is in no defeated set, so it resists
  every known attack, which overstates it for mules.
- First measurement: `docs/backtests/2026-12-17-face-onboarding.md`.

## Consequences
+ A fresh account cannot get a face through the bureau selfie, and an inconsistent onboarding
  shows up in the review queue with its own reason code.
+ No new provider call: it reads the lookup the decision already makes and the bureau's account
  age.
− The go-live date is configuration. If it is set later than the real one, some new accounts are
  treated as old (selfie offered); if earlier, some old ones are flagged.
− Accounts opened before the go-live keep ADR-0031's behavior: a customer without a face takes
  the bureau selfie.
− The 5% of old accounts without a face is a SYNTHETIC placeholder: the selfie's volume and cost
  in the backtest scale with it. The real share comes from the enrollment base.

## Alternatives
- Infer a bureau-checked face from the account's age when the lookup does not answer (C-ii):
  it fails open, so it was rejected.
- Treat an inconsistent new account like any customer without a face (B-ii): it offers a selfie
  to a fresh account, which is the case most likely to be fraud.
