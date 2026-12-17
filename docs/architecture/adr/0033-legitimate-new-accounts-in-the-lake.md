# ADR-0033: Legitimate new accounts in the synthetic lake
**Status:** Accepted · **Date:** 2026-12-17

## Context
Up to `synthetic-lake-v5`, every legitimate account existed before the 90-day window: only
10% were young when it started, and they aged out within a month. Every young account in the
lake was therefore an attacker's (mule account, credit abuse). The backtest could not show
what the rules that look at account age do to legitimate customers: face instead of review on
credit (ADR-0031 F), the new-account Pix limit (ADR-0028), the score rule `ACCOUNT_NEW` and the
onboarding inconsistency (ADR-0032).

## Decision
Product-owner answers (2026-12-17, all recommendations approved):
- **A. Volume.** 8% of legitimate subjects open their account inside the window, at a random
  instant of it, and act only after the opening (`LakeConfig.new_account_rate`, SYNTHETIC).
- **B. Profile.** One phone, first seen at the opening (device age = account age); one
  habitual network and one place; the same KYC and bureau flags as the base; a bit less active
  (`NEW_ACCOUNT_ACTIVITY` = 0.7 per day the account exists, SYNTHETIC).
- **C. Credit and Pix.** The same use as the base: 30% ask for credit, 80% use Pix, with the
  same amounts.
- **D. Face.** No onboarding failure: an account opened since the onboarding go-live has a
  bureau-checked face (ADR-0032). The inconsistency rule stays a guard.

Implementation: `synthetic-lake-v6`. A subject chosen as new gets its opening instant, and its
legitimate events are drawn only from then on (on the opening day, a time drawn before the
opening moves to the hour after it). Its weight in the activity draw is multiplied by 0.7 and
by the share of the window it exists. Account takeovers pick victims among accounts that
existed before the window, so no attack precedes its victim's opening.

## Consequences
+ Legitimate customers now reach the rules about young accounts, so the backtest can measure
  what they cost them: `docs/backtests/2026-12-17-new-accounts.md` (the report has a segment by
  account age).
− The new draws move the generator's random sequence: every column changes against v5, and
  reports are comparable only on the same lake.
− Accounts that exist before the window can still be 0 days old at its start with an old
  device (unchanged from v1); tests tell new accounts apart by an opening after the first day.
− The volume and profile are SYNTHETIC placeholders; the real ones come from the onboarding
  base.

## Alternatives
- A lower share (3%), or more pending KYC in the first week: more conservative or more
  realistic, but both move the measured friction; kept as parameters for sensitivity runs.
- A credit request right after the opening (card onboarding): a stronger assumption.
- 0.5% of new accounts without a face, to measure `NEW_ACCOUNT_FACE_INCONSISTENT`: rejected,
  the product owner made the face mandatory.
