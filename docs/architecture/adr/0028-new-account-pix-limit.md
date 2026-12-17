# ADR-0028: New-account Pix limit with manual review (policy-v4)
**Status:** Accepted · **Date:** 2026-12-16

## Context
After the SIM check (ADR-0026) and face on profile change (ADR-0027), mule accounts were the
largest loss left: 1 of 143 fraud events stopped, R$ 220k of fraud value not stopped in 14
days. A mule is a new account opened (or rented) to receive stolen money and pass it on fast.
Its own owner answers every factor, so no factor resists it (ADR-0025): only the decision
itself can stop it.

## Decision
Product-owner decision C (rule fine-tuning, block 2): "put it on hold and send it to manual
review". Numbers proposed and approved in the plan, adjustable in the policy:
- `[new_account_pix_limit] max_account_age_days = 30, limit_brl = "3000.00",
  window_hours = 24` in `policy-v4`. A Pix from an account younger than 30 days (bureau
  `account_age_days`) whose value plus the account's Pix in the rolling 24 h is over
  R$ 3,000 goes to `manual_review` with `NEW_ACCOUNT_PIX_LIMIT`: no challenge is opened, and
  it is checked before any OTP check, so the SIM check is not paid for a held Pix.
- Only an `allow` or a `step_up` is held; a `deny` or a review is already stricter and stays.
- **The window counts the Pix that were allowed or stepped up** (product-owner answer), at
  decision time. A held or denied Pix is not counted.
- **Online counter:** new port `PixVolumeStore`. Redis adapter (with
  `AAO_IDEMPOTENCY_BACKEND=redis`): one sorted set per subject, the same event counted once,
  entries older than 7 days dropped, the key expires when idle; shared by every process.
  In-memory adapter for local runs and tests. Read under `AAO_PIX_VOLUME_TIMEOUT_MS` (20 ms).
  The Pix is counted after the decision is recorded; a failed count is logged and never fails
  the decision (it only understates the window).
- **Fail safe (rule 7):** an unknown account age (bureau down) counts as new, and a new
  account whose window cannot be read goes to review with
  `NEW_ACCOUNT_PIX_VOLUME_UNAVAILABLE`. It never lets a new account through unchecked.
- Audit: the decision entry gets a `pix_limit` section (age, window, total, limit, reason).
- Backtest: each candidate keeps its own rolling window per subject, in time order, with the
  same pure functions (`domain/pix_limit.py`). New metrics: `pix_limit_reviews` and
  `legit_pix_limit_reviews`.
- `content_hash` leaves the section out when unset, so earlier policies keep their hash.

## Consequences
- 14-day backtest (`docs/backtests/2026-12-16-new-account-pix-limit.md`), `rules-v3`,
  compared with step 3 (`policy-v4` without the limit):
  - mule accounts: events stopped 1 → 99 of 143, attacks stopped 1 → 13 of 13, value not
    stopped R$ 220,059.85 → R$ 34,801.44;
  - overall: fraud stopped 54.19% → 76.98%, attacks stopped 46 → 58 of 58, value not stopped
    R$ 238,424.92 → R$ 53,166.51;
  - 98 Pix held for review, none legitimate; cost per 1k events slightly lower (held Pix skip
    their factor).
- What a mule still moves is the money under the limit before the first hold.
- **The legitimate cost is not measured by this lake:** it has no legitimate Pix from accounts
  under 30 days in the window (the youngest legitimate account is 76 days old). As a proxy,
  1.4% of legitimate customers of any age (195 of 13,663) go over R$ 3,000 of Pix in a day;
  if new customers behaved the same, about that share of new customers would meet a review in
  their first month. The review queue (ADR-0021) has to absorb them.
- The counter lives in Redis, outside the audit transaction: losing Redis loses the window
  (new accounts then go to review until it fills again), not the audit.

## Update (ADR-0033, synthetic-lake-v6)
With legitimate accounts opened inside the window, the limit was measured on them (90 days,
`docs/backtests/2026-12-17-new-accounts.md`): it holds 713 fraudulent and 49 legitimate Pix
(1.1% of the young legitimate customers' Pix, the ones over R$ 3,000 in 24 h), close to the
1.4% proxy above. Fraud stopped on accounts under 30 days goes from 31% to 79%.
