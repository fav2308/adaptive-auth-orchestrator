# Backtest 2026-12-17: legitimate new accounts (SYNTHETIC data)

How it was produced (ADR-0033, step 2):
```bash
python -m orchestrator.cli lake generate --end-date 2026-12-17 --overwrite  # synthetic-lake-v6
python -m orchestrator.cli backtest --days 90 \
  --candidate rules-v3:policy-v3 --candidate rules-v3:policy-v4 --candidate rules-v3:policy-v5 \
  --face-bureau-since 2026-09-17                       # attack-matrix-v3 (default)
```
Also run with `--days 14`. One counterfactual was run ad hoc and is not shipped: `rules-v3`
with 0 points for `ACCOUNT_NEW`, under `policy-v4`.

## Reading guide and findings
- `synthetic-lake-v6` opens 8% of legitimate accounts inside the window (ADR-0033). The report
  now has a segment by account age: `under_30_days` (the scorer's `ACCOUNT_NEW` threshold and
  the new-account Pix limit), `30_days_or_more`, `unknown` (bureau down).
- Over 90 days (2026-09-20 .. 2026-12-19, 495,005 events), legitimate customers younger than
  30 days made 15,167 events (3.1% of legitimate traffic): 10,050 logins, 4,520 Pix, 349 profile
  changes, 248 credit requests.
- v6 changes every column against v5, so these numbers compare only with each other.

### Legitimate customers under 30 days, 90 days

| | `policy-v3` | `policy-v4` | `policy-v5` |
|---|---:|---:|---:|
| Events with friction | 62.21% | 62.21% | 62.21% |
| Mean friction (0-5) | 0.8993 | 0.9248 | 0.9233 |
| Sent to review | 10 | 68 | 57 |
| Pix held by the new-account limit | - | 48 | 48 |
| Credit reviews swapped for face (F) | - | - | 1 |
| Bureau selfies (C) | - | - | 8 |
| Older customers: events with friction / mean friction | 37.38% / 0.4938 | 37.38% / 0.5187 | 37.38% / 0.5164 |

### 1. The `ACCOUNT_NEW` score rule (+10 points under 30 days)
Counterfactual, `policy-v4`, 90 days: the same scorer without the rule.

| Legitimate under 30 days | without `ACCOUNT_NEW` | with it (today) |
|---|---:|---:|
| Events with friction | 45.34% | **62.21%** (+16.9 pp) |
| Mean friction (0-5) | 0.6548 | 0.9248 |
| Step-ups (OTP / password / face) | 1,101 / 5,095 / 383 | 2,441 / 6,226 / 461 |
| **Fraud value not stopped, all accounts (BRL)** | 1,478,718.01 | **1,142,220.32** |

- The rule asks for about **2,550 more challenges** from new legitimate customers in 90 days.
  Most are logins that are now asked for OTP or a password. In exchange, it stops **R$ 336
  thousand** more fraud, all on young accounts (mule accounts and credit abuse): about R$ 132
  per extra challenge. Older customers are not touched.
- It is the main reason a new customer has more friction than an old one (62% against 37% of
  events). On the SYNTHETIC numbers, the rule pays for itself.

### 2. New-account Pix limit (ADR-0028), `policy-v3` → `policy-v4`, 90 days
- It holds **762 Pix: 713 fraud and 49 legitimate** (48 under 30 days, 1 with unknown age).
  That is 1.1% of the legitimate young customers' Pix (4,520), about one every two days. The
  48 are exactly their Pix that took the 24 h total over R$ 3,000.
- Fraud stopped on accounts under 30 days: 31.03% → **78.97%**. Pix fraud not stopped:
  R$ 2,157,036.65 → R$ 348,953.50.
- Per legitimate Pix held, the limit holds 14.6 fraudulent ones. Each held Pix is a manual
  review (friction 5) for a customer in their first month: the open question for the product
  owner is the time to release it.

### 3. Face instead of review on credit (ADR-0031 F), `policy-v4` → `policy-v5`, 90 days
- It replaces **466 credit reviews, only 2 of them legitimate** (1 under 30 days).
- The earlier report blamed this on the generator (no legitimate young accounts). With them,
  the result holds: legitimate young customers made 248 credit requests, but almost none
  landed in the manual-review band, which on credit is made of credit abuse (farm devices,
  emulators). **F's benefit is the analysts' time on frauds** that a bureau-checked face would
  stop anyway (decision B), not less friction for legitimate customers.

### 4. Bureau selfie (C) and the onboarding rule (ADR-0032)
- 415 legitimate selfies in 90 days (8 under 30 days), as in the v5 lake.
- No `NEW_ACCOUNT_FACE_INCONSISTENT` here: decision D made onboarding never fail. The rule stays
  a guard.

### Limits
- Shares, activity and amounts of new accounts are SYNTHETIC (ADR-0033); the friction numbers
  scale with them.
- The counterfactual without `ACCOUNT_NEW` is not a candidate scorer: it measures the rule, it
  does not propose removing it.
- The analyst's cost and the time to release a held Pix are not modeled.

---

# Backtest (SYNTHETIC data)

- Window (UTC): 2026-09-20T00:00:00+00:00 .. 2026-12-19T00:00:00+00:00
- Events: 495005 (2495 fraud in 326 attacks)
- Features: features-v2, recomputed every 24 h
- Prices: synthetic-2026-12 (same instant for every candidate)
- Attack matrix: attack-matrix-v3 (a step-up stops a fraud only with a factor that resists the attack)
- Face bureau at onboarding (ADR-0031): accounts opened since 2026-09-17 have a bureau-checked face
- Baseline for deltas: rules-v3+policy-v3

## Overall

| Metric | rules-v3+policy-v3 | rules-v3+policy-v4 | rules-v3+policy-v5 |
|---|---|---|---|
| Fraud events stopped (attack matrix) | 44.21% | 76.75% (+32.54 pp) | 76.75% (+32.54 pp) |
| Attacks stopped (any event, attack matrix) | 71.78% | 98.77% (+26.99 pp) | 98.77% (+26.99 pp) |
| Fraud value not stopped (BRL) | 2950303.4700 | 1142220.3200 (-1808083.15) | 1142220.3200 (-1808083.15) |
| Fraud events challenged or blocked (any step-up) | 98.48% | 98.48% (=) | 98.48% (=) |
| Attacks challenged or blocked (any event) | 100.00% | 100.00% (=) | 100.00% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) |
| Legit events with friction | 38.16% | 38.16% (=) | 38.16% (=) |
| Legit mean friction (0-5) | 0.5082 | 0.5329 (+0.0247) | 0.5307 (+0.0225) |
| Legit events denied | 5904 | 5904 (=) | 5904 (=) |
| Legit events sent to review | 301 | 894 (+593) | 348 (+47) |
| Pix held by the new-account limit | 0 | 762 (+762) | 762 (+762) |
| Legit Pix held by the new-account limit | 0 | 49 (+49) | 49 (+49) |
| Reviews swapped for face (bureau-checked face) | 0 | 0 (=) | 466 (+466) |
| Legit reviews swapped for face | 0 | 0 (=) | 2 (+2) |
| Reviews for no enrolled face | 0 | 553 (+553) | 0 (=) |
| Legit reviews for no enrolled face | 0 | 544 (+544) | 0 (=) |
| Bureau selfies (no enrolled face) | 0 | 0 (=) | 423 (+423) |
| Legit bureau selfies | 0 | 0 (=) | 415 (+415) |
| Bureau selfies failed (to manual review) | 0 | 0 (=) | 8 (+8) |
| OTP suspensions (failed face on profile change) | 0 | 45 (+45) | 47 (+47) |
| Legit events moved off OTP by a suspension | 0 | 14 (+14) | 14 (+14) |
| Estimated cost per 1k events (BRL) | 434.2596 | 448.7586 (+14.499) | 450.3540 (+16.0944) |

## By use case: credit_request

| Metric | rules-v3+policy-v3 | rules-v3+policy-v4 | rules-v3+policy-v5 |
|---|---|---|---|
| Fraud events stopped (attack matrix) | 92.69% | 92.69% (=) | 92.69% (=) |
| Attacks stopped (any event, attack matrix) | 98.73% | 98.73% (=) | 98.73% (=) |
| Fraud value not stopped (BRL) | 793266.8200 | 793266.8200 (=) | 793266.8200 (=) |
| Fraud events challenged or blocked (any step-up) | 100.00% | 100.00% (=) | 100.00% (=) |
| Attacks challenged or blocked (any event) | 100.00% | 100.00% (=) | 100.00% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) |
| Legit events with friction | 100.00% | 100.00% (=) | 100.00% (=) |
| Legit mean friction (0-5) | 1.1905 | 1.1911 (+0.0006) | 1.1906 (+0.0001) |
| Legit events denied | 0 | 0 (=) | 0 (=) |
| Legit events sent to review | 236 | 236 (=) | 234 (-2) |
| Pix held by the new-account limit | 0 | 0 (=) | 0 (=) |
| Legit Pix held by the new-account limit | 0 | 0 (=) | 0 (=) |
| Reviews swapped for face (bureau-checked face) | 0 | 0 (=) | 466 (+466) |
| Legit reviews swapped for face | 0 | 0 (=) | 2 (+2) |
| Reviews for no enrolled face | 0 | 0 (=) | 0 (=) |
| Legit reviews for no enrolled face | 0 | 0 (=) | 0 (=) |
| Bureau selfies (no enrolled face) | 0 | 0 (=) | 0 (=) |
| Legit bureau selfies | 0 | 0 (=) | 0 (=) |
| Bureau selfies failed (to manual review) | 0 | 0 (=) | 0 (=) |
| OTP suspensions (failed face on profile change) | 0 | 0 (=) | 0 (=) |
| Legit events moved off OTP by a suspension | 0 | 0 (=) | 0 (=) |
| Estimated cost per 1k events (BRL) | 436.7963 | 439.8600 (+3.0637) | 473.9634 (+37.1671) |

## By use case: login

| Metric | rules-v3+policy-v3 | rules-v3+policy-v4 | rules-v3+policy-v5 |
|---|---|---|---|
| Fraud events stopped (attack matrix) | 21.17% | 21.90% (+0.73 pp) | 21.90% (+0.73 pp) |
| Attacks stopped (any event, attack matrix) | 18.22% | 19.03% (+0.81 pp) | 19.03% (+0.81 pp) |
| Fraud value not stopped (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) |
| Fraud events challenged or blocked (any step-up) | 90.75% | 90.75% (=) | 90.75% (=) |
| Attacks challenged or blocked (any event) | 96.36% | 96.36% (=) | 96.36% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) |
| Legit events with friction | 6.31% | 6.31% (=) | 6.31% (=) |
| Legit mean friction (0-5) | 0.1244 | 0.1244 (=) | 0.1244 (=) |
| Legit events denied | 3813 | 3813 (=) | 3813 (=) |
| Legit events sent to review | 0 | 0 (=) | 0 (=) |
| Pix held by the new-account limit | 0 | 0 (=) | 0 (=) |
| Legit Pix held by the new-account limit | 0 | 0 (=) | 0 (=) |
| Reviews swapped for face (bureau-checked face) | 0 | 0 (=) | 0 (=) |
| Legit reviews swapped for face | 0 | 0 (=) | 0 (=) |
| Reviews for no enrolled face | 0 | 0 (=) | 0 (=) |
| Legit reviews for no enrolled face | 0 | 0 (=) | 0 (=) |
| Bureau selfies (no enrolled face) | 0 | 0 (=) | 0 (=) |
| Legit bureau selfies | 0 | 0 (=) | 0 (=) |
| Bureau selfies failed (to manual review) | 0 | 0 (=) | 0 (=) |
| OTP suspensions (failed face on profile change) | 0 | 0 (=) | 0 (=) |
| Legit events moved off OTP by a suspension | 0 | 4 (+4) | 4 (+4) |
| Estimated cost per 1k events (BRL) | 428.7245 | 429.3132 (+0.5887) | 429.3132 (+0.5887) |

## By use case: pix

| Metric | rules-v3+policy-v3 | rules-v3+policy-v4 | rules-v3+policy-v5 |
|---|---|---|---|
| Fraud events stopped (attack matrix) | 24.45% | 84.08% (+59.63 pp) | 84.08% (+59.63 pp) |
| Attacks stopped (any event, attack matrix) | 57.49% | 98.38% (+40.89 pp) | 98.38% (+40.89 pp) |
| Fraud value not stopped (BRL) | 2157036.6500 | 348953.5000 (-1808083.15) | 348953.5000 (-1808083.15) |
| Fraud events challenged or blocked (any step-up) | 100.00% | 100.00% (=) | 100.00% (=) |
| Attacks challenged or blocked (any event) | 100.00% | 100.00% (=) | 100.00% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) |
| Legit events with friction | 100.00% | 100.00% (=) | 100.00% (=) |
| Legit mean friction (0-5) | 1.1882 | 1.19 (+0.0018) | 1.19 (+0.0018) |
| Legit events denied | 1950 | 1950 (=) | 1950 (=) |
| Legit events sent to review | 0 | 49 (+49) | 49 (+49) |
| Pix held by the new-account limit | 0 | 762 (+762) | 762 (+762) |
| Legit Pix held by the new-account limit | 0 | 49 (+49) | 49 (+49) |
| Reviews swapped for face (bureau-checked face) | 0 | 0 (=) | 0 (=) |
| Legit reviews swapped for face | 0 | 0 (=) | 0 (=) |
| Reviews for no enrolled face | 0 | 0 (=) | 0 (=) |
| Legit reviews for no enrolled face | 0 | 0 (=) | 0 (=) |
| Bureau selfies (no enrolled face) | 0 | 0 (=) | 0 (=) |
| Legit bureau selfies | 0 | 0 (=) | 0 (=) |
| Bureau selfies failed (to manual review) | 0 | 0 (=) | 0 (=) |
| OTP suspensions (failed face on profile change) | 0 | 0 (=) | 0 (=) |
| Legit events moved off OTP by a suspension | 0 | 10 (+10) | 10 (+10) |
| Estimated cost per 1k events (BRL) | 439.5834 | 444.0817 (+4.4983) | 444.0814 (+4.498) |

## By use case: profile_change

| Metric | rules-v3+policy-v3 | rules-v3+policy-v4 | rules-v3+policy-v5 |
|---|---|---|---|
| Fraud events stopped (attack matrix) | 81.37% | 100.00% (+18.63 pp) | 100.00% (+18.63 pp) |
| Attacks stopped (any event, attack matrix) | 81.37% | 100.00% (+18.63 pp) | 100.00% (+18.63 pp) |
| Fraud value not stopped (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) |
| Fraud events challenged or blocked (any step-up) | 100.00% | 100.00% (=) | 100.00% (=) |
| Attacks challenged or blocked (any event) | 100.00% | 100.00% (=) | 100.00% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) |
| Legit events with friction | 100.00% | 100.00% (=) | 100.00% (=) |
| Legit mean friction (0-5) | 2.1146 | 3.1276 (+1.013) | 3.035 (+0.9204) |
| Legit events denied | 141 | 141 (=) | 141 (=) |
| Legit events sent to review | 65 | 609 (+544) | 65 (=) |
| Pix held by the new-account limit | 0 | 0 (=) | 0 (=) |
| Legit Pix held by the new-account limit | 0 | 0 (=) | 0 (=) |
| Reviews swapped for face (bureau-checked face) | 0 | 0 (=) | 0 (=) |
| Legit reviews swapped for face | 0 | 0 (=) | 0 (=) |
| Reviews for no enrolled face | 0 | 553 (+553) | 0 (=) |
| Legit reviews for no enrolled face | 0 | 544 (+544) | 0 (=) |
| Bureau selfies (no enrolled face) | 0 | 0 (=) | 423 (+423) |
| Legit bureau selfies | 0 | 0 (=) | 415 (+415) |
| Bureau selfies failed (to manual review) | 0 | 0 (=) | 8 (+8) |
| OTP suspensions (failed face on profile change) | 0 | 45 (+45) | 47 (+47) |
| Legit events moved off OTP by a suspension | 0 | 0 (=) | 0 (=) |
| Estimated cost per 1k events (BRL) | 517.5394 | 1047.8419 (+530.3025) | 1088.2407 (+570.7013) |

## By scenario: account_takeover

| Metric | rules-v3+policy-v3 | rules-v3+policy-v4 | rules-v3+policy-v5 |
|---|---|---|---|
| Fraud events stopped (attack matrix) | 71.58% | 71.58% (=) | 71.58% (=) |
| Attacks stopped (any event, attack matrix) | 97.35% | 97.35% (=) | 97.35% (=) |
| Fraud value not stopped (BRL) | 111446.5000 | 111446.5000 (=) | 111446.5000 (=) |
| Fraud events challenged or blocked (any step-up) | 99.83% | 99.83% (=) | 99.83% (=) |
| Attacks challenged or blocked (any event) | 100.00% | 100.00% (=) | 100.00% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) |
| Legit events with friction | - | - | - |
| Legit mean friction (0-5) | - | - | - |
| Legit events denied | 0 | 0 (=) | 0 (=) |
| Legit events sent to review | 0 | 0 (=) | 0 (=) |
| Pix held by the new-account limit | 0 | 0 (=) | 0 (=) |
| Legit Pix held by the new-account limit | 0 | 0 (=) | 0 (=) |
| Reviews swapped for face (bureau-checked face) | 0 | 0 (=) | 0 (=) |
| Legit reviews swapped for face | 0 | 0 (=) | 0 (=) |
| Reviews for no enrolled face | 0 | 2 (+2) | 0 (=) |
| Legit reviews for no enrolled face | 0 | 0 (=) | 0 (=) |
| Bureau selfies (no enrolled face) | 0 | 0 (=) | 2 (+2) |
| Legit bureau selfies | 0 | 0 (=) | 0 (=) |
| Bureau selfies failed (to manual review) | 0 | 0 (=) | 2 (+2) |
| OTP suspensions (failed face on profile change) | 0 | 1 (+1) | 1 (+1) |
| Legit events moved off OTP by a suspension | 0 | 0 (=) | 0 (=) |
| Estimated cost per 1k events (BRL) | 675.3771 | 682.2863 (+6.9092) | 685.5023 (+10.1252) |

## By scenario: credit_abuse

| Metric | rules-v3+policy-v3 | rules-v3+policy-v4 | rules-v3+policy-v5 |
|---|---|---|---|
| Fraud events stopped (attack matrix) | 92.69% | 92.69% (=) | 92.69% (=) |
| Attacks stopped (any event, attack matrix) | 98.73% | 98.73% (=) | 98.73% (=) |
| Fraud value not stopped (BRL) | 793266.8200 | 793266.8200 (=) | 793266.8200 (=) |
| Fraud events challenged or blocked (any step-up) | 100.00% | 100.00% (=) | 100.00% (=) |
| Attacks challenged or blocked (any event) | 100.00% | 100.00% (=) | 100.00% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) |
| Legit events with friction | - | - | - |
| Legit mean friction (0-5) | - | - | - |
| Legit events denied | 0 | 0 (=) | 0 (=) |
| Legit events sent to review | 0 | 0 (=) | 0 (=) |
| Pix held by the new-account limit | 0 | 0 (=) | 0 (=) |
| Legit Pix held by the new-account limit | 0 | 0 (=) | 0 (=) |
| Reviews swapped for face (bureau-checked face) | 0 | 0 (=) | 464 (+464) |
| Legit reviews swapped for face | 0 | 0 (=) | 0 (=) |
| Reviews for no enrolled face | 0 | 0 (=) | 0 (=) |
| Legit reviews for no enrolled face | 0 | 0 (=) | 0 (=) |
| Bureau selfies (no enrolled face) | 0 | 0 (=) | 0 (=) |
| Legit bureau selfies | 0 | 0 (=) | 0 (=) |
| Bureau selfies failed (to manual review) | 0 | 0 (=) | 0 (=) |
| OTP suspensions (failed face on profile change) | 0 | 0 (=) | 0 (=) |
| Legit events moved off OTP by a suspension | 0 | 0 (=) | 0 (=) |
| Estimated cost per 1k events (BRL) | 467.0359 | 469.4104 (+2.3745) | 940.2609 (+473.225) |

## By scenario: legitimate

| Metric | rules-v3+policy-v3 | rules-v3+policy-v4 | rules-v3+policy-v5 |
|---|---|---|---|
| Fraud events stopped (attack matrix) | - | - | - |
| Attacks stopped (any event, attack matrix) | - | - | - |
| Fraud value not stopped (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) |
| Fraud events challenged or blocked (any step-up) | - | - | - |
| Attacks challenged or blocked (any event) | - | - | - |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) |
| Legit events with friction | 38.16% | 38.16% (=) | 38.16% (=) |
| Legit mean friction (0-5) | 0.5082 | 0.5329 (+0.0247) | 0.5307 (+0.0225) |
| Legit events denied | 5904 | 5904 (=) | 5904 (=) |
| Legit events sent to review | 301 | 894 (+593) | 348 (+47) |
| Pix held by the new-account limit | 0 | 49 (+49) | 49 (+49) |
| Legit Pix held by the new-account limit | 0 | 49 (+49) | 49 (+49) |
| Reviews swapped for face (bureau-checked face) | 0 | 0 (=) | 2 (+2) |
| Legit reviews swapped for face | 0 | 0 (=) | 2 (+2) |
| Reviews for no enrolled face | 0 | 544 (+544) | 0 (=) |
| Legit reviews for no enrolled face | 0 | 544 (+544) | 0 (=) |
| Bureau selfies (no enrolled face) | 0 | 0 (=) | 415 (+415) |
| Legit bureau selfies | 0 | 0 (=) | 415 (+415) |
| Bureau selfies failed (to manual review) | 0 | 0 (=) | 0 (=) |
| OTP suspensions (failed face on profile change) | 0 | 12 (+12) | 13 (+13) |
| Legit events moved off OTP by a suspension | 0 | 14 (+14) | 14 (+14) |
| Estimated cost per 1k events (BRL) | 433.4139 | 448.2137 (+14.7998) | 449.1729 (+15.759) |

## By scenario: mule_account

| Metric | rules-v3+policy-v3 | rules-v3+policy-v4 | rules-v3+policy-v5 |
|---|---|---|---|
| Fraud events stopped (attack matrix) | 4.08% | 72.69% (+68.61 pp) | 72.69% (+68.61 pp) |
| Attacks stopped (any event, attack matrix) | 22.58% | 100.00% (+77.42 pp) | 100.00% (+77.42 pp) |
| Fraud value not stopped (BRL) | 1521372.4500 | 237507.0000 (-1283865.45) | 237507.0000 (-1283865.45) |
| Fraud events challenged or blocked (any step-up) | 100.00% | 100.00% (=) | 100.00% (=) |
| Attacks challenged or blocked (any event) | 100.00% | 100.00% (=) | 100.00% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) |
| Legit events with friction | - | - | - |
| Legit mean friction (0-5) | - | - | - |
| Legit events denied | 0 | 0 (=) | 0 (=) |
| Legit events sent to review | 0 | 0 (=) | 0 (=) |
| Pix held by the new-account limit | 0 | 706 (+706) | 706 (+706) |
| Legit Pix held by the new-account limit | 0 | 0 (=) | 0 (=) |
| Reviews swapped for face (bureau-checked face) | 0 | 0 (=) | 0 (=) |
| Legit reviews swapped for face | 0 | 0 (=) | 0 (=) |
| Reviews for no enrolled face | 0 | 0 (=) | 0 (=) |
| Legit reviews for no enrolled face | 0 | 0 (=) | 0 (=) |
| Bureau selfies (no enrolled face) | 0 | 0 (=) | 0 (=) |
| Legit bureau selfies | 0 | 0 (=) | 0 (=) |
| Bureau selfies failed (to manual review) | 0 | 0 (=) | 0 (=) |
| OTP suspensions (failed face on profile change) | 0 | 0 (=) | 0 (=) |
| Legit events moved off OTP by a suspension | 0 | 0 (=) | 0 (=) |
| Estimated cost per 1k events (BRL) | 655.7658 | 486.9473 (-168.8185) | 486.9473 (-168.8185) |

## By scenario: sim_swap

| Metric | rules-v3+policy-v3 | rules-v3+policy-v4 | rules-v3+policy-v5 |
|---|---|---|---|
| Fraud events stopped (attack matrix) | 16.81% | 62.50% (+45.69 pp) | 62.50% (+45.69 pp) |
| Attacks stopped (any event, attack matrix) | 60.98% | 100.00% (+39.02 pp) | 100.00% (+39.02 pp) |
| Fraud value not stopped (BRL) | 524217.7000 | 0.0000 (-524217.7) | 0.0000 (-524217.7) |
| Fraud events challenged or blocked (any step-up) | 84.05% | 84.05% (=) | 84.05% (=) |
| Attacks challenged or blocked (any event) | 100.00% | 100.00% (=) | 100.00% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) |
| Legit events with friction | - | - | - |
| Legit mean friction (0-5) | - | - | - |
| Legit events denied | 0 | 0 (=) | 0 (=) |
| Legit events sent to review | 0 | 0 (=) | 0 (=) |
| Pix held by the new-account limit | 0 | 7 (+7) | 7 (+7) |
| Legit Pix held by the new-account limit | 0 | 0 (=) | 0 (=) |
| Reviews swapped for face (bureau-checked face) | 0 | 0 (=) | 0 (=) |
| Legit reviews swapped for face | 0 | 0 (=) | 0 (=) |
| Reviews for no enrolled face | 0 | 7 (+7) | 0 (=) |
| Legit reviews for no enrolled face | 0 | 0 (=) | 0 (=) |
| Bureau selfies (no enrolled face) | 0 | 0 (=) | 6 (+6) |
| Legit bureau selfies | 0 | 0 (=) | 0 (=) |
| Bureau selfies failed (to manual review) | 0 | 0 (=) | 6 (+6) |
| OTP suspensions (failed face on profile change) | 0 | 32 (+32) | 33 (+33) |
| Legit events moved off OTP by a suspension | 0 | 0 (=) | 0 (=) |
| Estimated cost per 1k events (BRL) | 554.6125 | 796.6849 (+242.0724) | 823.3810 (+268.7685) |

## By account age: under_30_days

| Metric | rules-v3+policy-v3 | rules-v3+policy-v4 | rules-v3+policy-v5 |
|---|---|---|---|
| Fraud events stopped (attack matrix) | 31.03% | 78.97% (+47.94 pp) | 78.97% (+47.94 pp) |
| Attacks stopped (any event, attack matrix) | 54.86% | 98.86% (+44.00 pp) | 98.86% (+44.00 pp) |
| Fraud value not stopped (BRL) | 1954624.4200 | 635215.1400 (-1319409.28) | 635215.1400 (-1319409.28) |
| Fraud events challenged or blocked (any step-up) | 100.00% | 100.00% (=) | 100.00% (=) |
| Attacks challenged or blocked (any event) | 100.00% | 100.00% (=) | 100.00% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) |
| Legit events with friction | 62.21% | 62.21% (=) | 62.21% (=) |
| Legit mean friction (0-5) | 0.8993 | 0.9248 (+0.0255) | 0.9233 (+0.024) |
| Legit events denied | 239 | 239 (=) | 239 (=) |
| Legit events sent to review | 10 | 68 (+58) | 57 (+47) |
| Pix held by the new-account limit | 0 | 759 (+759) | 759 (+759) |
| Legit Pix held by the new-account limit | 0 | 48 (+48) | 48 (+48) |
| Reviews swapped for face (bureau-checked face) | 0 | 0 (=) | 345 (+345) |
| Legit reviews swapped for face | 0 | 0 (=) | 1 (+1) |
| Reviews for no enrolled face | 0 | 11 (+11) | 0 (=) |
| Legit reviews for no enrolled face | 0 | 10 (+10) | 0 (=) |
| Bureau selfies (no enrolled face) | 0 | 0 (=) | 9 (+9) |
| Legit bureau selfies | 0 | 0 (=) | 8 (+8) |
| Bureau selfies failed (to manual review) | 0 | 0 (=) | 1 (+1) |
| OTP suspensions (failed face on profile change) | 0 | 2 (+2) | 2 (+2) |
| Legit events moved off OTP by a suspension | 0 | 0 (=) | 0 (=) |
| Estimated cost per 1k events (BRL) | 463.3028 | 466.3426 (+3.0398) | 480.7422 (+17.4394) |

## By account age: 30_days_or_more

| Metric | rules-v3+policy-v3 | rules-v3+policy-v4 | rules-v3+policy-v5 |
|---|---|---|---|
| Fraud events stopped (attack matrix) | 63.19% | 73.32% (+10.13 pp) | 73.32% (+10.13 pp) |
| Attacks stopped (any event, attack matrix) | 90.45% | 97.73% (+7.28 pp) | 97.73% (+7.28 pp) |
| Fraud value not stopped (BRL) | 993064.9200 | 506112.2700 (-486952.65) | 506112.2700 (-486952.65) |
| Fraud events challenged or blocked (any step-up) | 96.19% | 96.19% (=) | 96.19% (=) |
| Attacks challenged or blocked (any event) | 100.00% | 100.00% (=) | 100.00% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) |
| Legit events with friction | 37.38% | 37.38% (=) | 37.38% (=) |
| Legit mean friction (0-5) | 0.4938 | 0.5187 (+0.0249) | 0.5164 (+0.0226) |
| Legit events denied | 5622 | 5622 (=) | 5622 (=) |
| Legit events sent to review | 254 | 786 (+532) | 253 (-1) |
| Pix held by the new-account limit | 0 | 0 (=) | 0 (=) |
| Legit Pix held by the new-account limit | 0 | 0 (=) | 0 (=) |
| Reviews swapped for face (bureau-checked face) | 0 | 0 (=) | 121 (+121) |
| Legit reviews swapped for face | 0 | 0 (=) | 1 (+1) |
| Reviews for no enrolled face | 0 | 540 (+540) | 0 (=) |
| Legit reviews for no enrolled face | 0 | 532 (+532) | 0 (=) |
| Bureau selfies (no enrolled face) | 0 | 0 (=) | 413 (+413) |
| Legit bureau selfies | 0 | 0 (=) | 406 (+406) |
| Bureau selfies failed (to manual review) | 0 | 0 (=) | 7 (+7) |
| OTP suspensions (failed face on profile change) | 0 | 43 (+43) | 45 (+45) |
| Legit events moved off OTP by a suspension | 0 | 14 (+14) | 14 (+14) |
| Estimated cost per 1k events (BRL) | 434.9177 | 449.8360 (+14.9183) | 450.9886 (+16.0709) |

## By account age: unknown

| Metric | rules-v3+policy-v3 | rules-v3+policy-v4 | rules-v3+policy-v5 |
|---|---|---|---|
| Fraud events stopped (attack matrix) | 73.68% | 84.21% (+10.53 pp) | 84.21% (+10.53 pp) |
| Attacks stopped (any event, attack matrix) | 73.68% | 84.21% (+10.53 pp) | 84.21% (+10.53 pp) |
| Fraud value not stopped (BRL) | 2614.1300 | 892.9100 (-1721.22) | 892.9100 (-1721.22) |
| Fraud events challenged or blocked (any step-up) | 100.00% | 100.00% (=) | 100.00% (=) |
| Attacks challenged or blocked (any event) | 100.00% | 100.00% (=) | 100.00% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) |
| Legit events with friction | 40.62% | 40.62% (=) | 40.62% (=) |
| Legit mean friction (0-5) | 0.8669 | 0.871 (+0.0041) | 0.8694 (+0.0025) |
| Legit events denied | 43 | 43 (=) | 43 (=) |
| Legit events sent to review | 37 | 40 (+3) | 38 (+1) |
| Pix held by the new-account limit | 0 | 3 (+3) | 3 (+3) |
| Legit Pix held by the new-account limit | 0 | 1 (+1) | 1 (+1) |
| Reviews swapped for face (bureau-checked face) | 0 | 0 (=) | 0 (=) |
| Legit reviews swapped for face | 0 | 0 (=) | 0 (=) |
| Reviews for no enrolled face | 0 | 2 (+2) | 0 (=) |
| Legit reviews for no enrolled face | 0 | 2 (+2) | 0 (=) |
| Bureau selfies (no enrolled face) | 0 | 0 (=) | 1 (+1) |
| Legit bureau selfies | 0 | 0 (=) | 1 (+1) |
| Bureau selfies failed (to manual review) | 0 | 0 (=) | 0 (=) |
| OTP suspensions (failed face on profile change) | 0 | 0 (=) | 0 (=) |
| Legit events moved off OTP by a suspension | 0 | 0 (=) | 0 (=) |
| Estimated cost per 1k events (BRL) | 112.5097 | 123.4592 (+10.9495) | 124.1032 (+11.5935) |

## Factors asked when a fraud was stepped up

- rules-v3+policy-v3: {'face_biometrics': 583, 'otp_whatsapp': 897, 'transactional_password': 140}
- rules-v3+policy-v4: {'face_biometrics': 441, 'otp_whatsapp': 318, 'transactional_password': 139}
- rules-v3+policy-v5: {'face_biometrics': 906, 'face_bureau_match': 8, 'otp_whatsapp': 318, 'transactional_password': 139}

## Factors asked of legitimate users

- rules-v3+policy-v3: {'face_biometrics': 1720, 'otp_whatsapp': 34069, 'transactional_password': 145957}
- rules-v3+policy-v4: {'face_biometrics': 12137, 'otp_whatsapp': 23059, 'transactional_password': 145957}
- rules-v3+policy-v5: {'face_biometrics': 12268, 'face_bureau_match': 415, 'otp_whatsapp': 23059, 'transactional_password': 145957}

