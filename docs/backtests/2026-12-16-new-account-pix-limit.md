# Backtest 2026-12-16: new-account Pix limit (SYNTHETIC data)

How it was produced (ADR-0028):
```bash
make lake                       # default SYNTHETIC lake: seed 42, synthetic-lake-v4, ends 2026-12-16
python -m orchestrator.cli backtest --days 14   # default candidates, attack-matrix-v1
```

## Reading guide and findings
- `policy-v4` now has the whole of block 2: SIM check (ADR-0026), face on profile change with
  OTP suspension (ADR-0027) and the new-account Pix limit (ADR-0028): an account under 30
  days whose Pix in the rolling 24 h plus the current one go over R$ 3,000 is held for
  manual review. The replay keeps its own window per subject, counting Pix allowed or stepped
  up.
- What step 4 adds, isolated against step 3 (`policy-v4` without the limit, same run):

| | step 3 | `policy-v4` (+ Pix limit) |
|---|---|---|
| Fraud events stopped (overall) | 54.19% | **76.98%** |
| Attacks stopped | 46 of 58 | **58 of 58** |
| Fraud value not stopped (BRL) | 238,424.92 | **53,166.51** |
| Mule account: events stopped | 1 of 143 | **99 of 143** |
| Mule account: attacks stopped | 1 of 13 | **13 of 13** |
| Mule account: value not stopped (BRL) | 220,059.85 | **34,801.44** |
| Pix held for review (legitimate) | - | 98 (0) |
| Cost per 1k events (BRL) | 449.61 | 449.25 |

- What a mule still moves is its money under the limit before the first hold.
- **The cost to legitimate customers is not measured here.** The lake has no legitimate Pix
  from accounts under 30 days in this window (the youngest legitimate account is 76 days old),
  so "0 legitimate held" says nothing. Proxy: 1.4% of legitimate customers of any age (195 of
  13,663) go over R$ 3,000 of Pix in a day (1.0% of customer-days). If new customers behaved the
  same, about that share would meet a review in their first month.
- Weights, attacks and rates are SYNTHETIC: these numbers compare candidates on the same
  events.

---

# Backtest (SYNTHETIC data)

- Window (UTC): 2026-12-04T00:00:00+00:00 .. 2026-12-18T00:00:00+00:00
- Events: 72509 (430 fraud in 58 attacks)
- Features: features-v2, recomputed every 24 h
- Prices: synthetic-2026-12 (same instant for every candidate)
- Attack matrix: attack-matrix-v1 (a step-up stops a fraud only with a factor that resists the attack)
- Baseline for deltas: rules-v1+policy-v1

## Overall

| Metric | rules-v1+policy-v1 | rules-v2+policy-v1 | rules-v3+policy-v1 | rules-v3+policy-v3 | rules-v3+policy-v4 |
|---|---|---|---|---|---|
| Fraud events stopped (attack matrix) | 38.37% | 47.21% (+8.84 pp) | 47.21% (+8.84 pp) | 47.21% (+8.84 pp) | 76.98% (+38.61 pp) |
| Attacks stopped (any event, attack matrix) | 68.97% | 72.41% (+3.44 pp) | 72.41% (+3.44 pp) | 72.41% (+3.44 pp) | 100.00% (+31.03 pp) |
| Fraud value not stopped (BRL) | 555213.5900 | 394950.8300 (-160262.76) | 394950.8300 (-160262.76) | 394950.8300 (-160262.76) | 53166.5100 (-502047.08) |
| Fraud events challenged or blocked (any step-up) | 96.05% | 97.91% (+1.86 pp) | 97.91% (+1.86 pp) | 97.91% (+1.86 pp) | 97.91% (+1.86 pp) |
| Attacks challenged or blocked (any event) | 100.00% | 100.00% (=) | 100.00% (=) | 100.00% (=) | 100.00% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) |
| Legit events with friction | 37.07% | 37.18% (+0.11 pp) | 36.27% (-0.80 pp) | 35.94% (-1.13 pp) | 35.94% (-1.13 pp) |
| Legit mean friction (0-5) | 0.4787 | 0.481 (+0.0023) | 0.469 (-0.0097) | 0.4624 (-0.0163) | 0.4863 (+0.0076) |
| Legit events denied | 618 | 620 (+2) | 620 (+2) | 620 (+2) | 620 (+2) |
| Legit events sent to review | 43 | 43 (=) | 43 (=) | 43 (=) | 43 (=) |
| Pix held by the new-account limit | 0 | 0 (=) | 0 (=) | 0 (=) | 98 (+98) |
| Legit Pix held by the new-account limit | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| OTP suspensions (failed face on profile change) | 0 | 0 (=) | 0 (=) | 0 (=) | 11 (+11) |
| Legit events moved off OTP by a suspension | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| Estimated cost per 1k events (BRL) | 433.0513 | 433.5314 (+0.4801) | 433.3805 (+0.3292) | 433.2071 (+0.1558) | 449.2458 (+16.1945) |

## By use case: credit_request

| Metric | rules-v1+policy-v1 | rules-v2+policy-v1 | rules-v3+policy-v1 | rules-v3+policy-v3 | rules-v3+policy-v4 |
|---|---|---|---|---|---|
| Fraud events stopped (attack matrix) | 95.70% | 100.00% (+4.30 pp) | 100.00% (+4.30 pp) | 100.00% (+4.30 pp) | 100.00% (+4.30 pp) |
| Attacks stopped (any event, attack matrix) | 100.00% | 100.00% (=) | 100.00% (=) | 100.00% (=) | 100.00% (=) |
| Fraud value not stopped (BRL) | 54016.7300 | 0.0000 (-54016.73) | 0.0000 (-54016.73) | 0.0000 (-54016.73) | 0.0000 (-54016.73) |
| Fraud events challenged or blocked (any step-up) | 100.00% | 100.00% (=) | 100.00% (=) | 100.00% (=) | 100.00% (=) |
| Attacks challenged or blocked (any event) | 100.00% | 100.00% (=) | 100.00% (=) | 100.00% (=) | 100.00% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) |
| Legit events with friction | 100.00% | 100.00% (=) | 100.00% (=) | 100.00% (=) | 100.00% (=) |
| Legit mean friction (0-5) | 1.1335 | 1.1398 (+0.0063) | 1.1398 (+0.0063) | 1.1398 (+0.0063) | 1.1406 (+0.0071) |
| Legit events denied | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| Legit events sent to review | 31 | 31 (=) | 31 (=) | 31 (=) | 31 (=) |
| Pix held by the new-account limit | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| Legit Pix held by the new-account limit | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| OTP suspensions (failed face on profile change) | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| Legit events moved off OTP by a suspension | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| Estimated cost per 1k events (BRL) | 434.1643 | 432.5201 (-1.6442) | 432.5201 (-1.6442) | 432.5201 (-1.6442) | 434.0531 (-0.1112) |

## By use case: login

| Metric | rules-v1+policy-v1 | rules-v2+policy-v1 | rules-v3+policy-v1 | rules-v3+policy-v3 | rules-v3+policy-v4 |
|---|---|---|---|---|---|
| Fraud events stopped (attack matrix) | 9.52% | 23.81% (+14.29 pp) | 23.81% (+14.29 pp) | 23.81% (+14.29 pp) | 23.81% (+14.29 pp) |
| Attacks stopped (any event, attack matrix) | 8.51% | 21.28% (+12.77 pp) | 21.28% (+12.77 pp) | 21.28% (+12.77 pp) | 21.28% (+12.77 pp) |
| Fraud value not stopped (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) |
| Fraud events challenged or blocked (any step-up) | 79.76% | 89.29% (+9.53 pp) | 89.29% (+9.53 pp) | 89.29% (+9.53 pp) | 89.29% (+9.53 pp) |
| Attacks challenged or blocked (any event) | 80.85% | 97.87% (+17.02 pp) | 97.87% (+17.02 pp) | 97.87% (+17.02 pp) | 97.87% (+17.02 pp) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) |
| Legit events with friction | 4.67% | 4.83% (+0.16 pp) | 3.46% (-1.21 pp) | 2.96% (-1.71 pp) | 2.96% (-1.71 pp) |
| Legit mean friction (0-5) | 0.1004 | 0.1021 (+0.0017) | 0.084 (-0.0164) | 0.074 (-0.0264) | 0.074 (-0.0264) |
| Legit events denied | 401 | 401 (=) | 401 (=) | 401 (=) | 401 (=) |
| Legit events sent to review | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| Pix held by the new-account limit | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| Legit Pix held by the new-account limit | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| OTP suspensions (failed face on profile change) | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| Legit events moved off OTP by a suspension | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| Estimated cost per 1k events (BRL) | 428.6518 | 428.8631 (+0.2113) | 428.6335 (-0.0183) | 428.3698 (-0.282) | 428.8515 (+0.1997) |

## By use case: pix

| Metric | rules-v1+policy-v1 | rules-v2+policy-v1 | rules-v3+policy-v1 | rules-v3+policy-v3 | rules-v3+policy-v4 |
|---|---|---|---|---|---|
| Fraud events stopped (attack matrix) | 19.28% | 29.15% (+9.87 pp) | 29.15% (+9.87 pp) | 29.15% (+9.87 pp) | 84.30% (+65.02 pp) |
| Attacks stopped (any event, attack matrix) | 40.43% | 55.32% (+14.89 pp) | 55.32% (+14.89 pp) | 55.32% (+14.89 pp) | 97.87% (+57.44 pp) |
| Fraud value not stopped (BRL) | 501196.8600 | 394950.8300 (-106246.03) | 394950.8300 (-106246.03) | 394950.8300 (-106246.03) | 53166.5100 (-448030.35) |
| Fraud events challenged or blocked (any step-up) | 100.00% | 100.00% (=) | 100.00% (=) | 100.00% (=) | 100.00% (=) |
| Attacks challenged or blocked (any event) | 100.00% | 100.00% (=) | 100.00% (=) | 100.00% (=) | 100.00% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) |
| Legit events with friction | 100.00% | 100.00% (=) | 100.00% (=) | 100.00% (=) | 100.00% (=) |
| Legit mean friction (0-5) | 1.1449 | 1.148 (+0.0031) | 1.148 (+0.0031) | 1.148 (+0.0031) | 1.1484 (+0.0035) |
| Legit events denied | 198 | 200 (+2) | 200 (+2) | 200 (+2) | 200 (+2) |
| Legit events sent to review | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| Pix held by the new-account limit | 0 | 0 (=) | 0 (=) | 0 (=) | 98 (+98) |
| Legit Pix held by the new-account limit | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| OTP suspensions (failed face on profile change) | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| Legit events moved off OTP by a suspension | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| Estimated cost per 1k events (BRL) | 436.6384 | 438.0564 (+1.418) | 438.0564 (+1.418) | 438.0564 (+1.418) | 441.9428 (+5.3044) |

## By use case: profile_change

| Metric | rules-v1+policy-v1 | rules-v2+policy-v1 | rules-v3+policy-v1 | rules-v3+policy-v3 | rules-v3+policy-v4 |
|---|---|---|---|---|---|
| Fraud events stopped (attack matrix) | 83.33% | 83.33% (=) | 83.33% (=) | 83.33% (=) | 100.00% (+16.67 pp) |
| Attacks stopped (any event, attack matrix) | 83.33% | 83.33% (=) | 83.33% (=) | 83.33% (=) | 100.00% (+16.67 pp) |
| Fraud value not stopped (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) |
| Fraud events challenged or blocked (any step-up) | 100.00% | 100.00% (=) | 100.00% (=) | 100.00% (=) | 100.00% (=) |
| Attacks challenged or blocked (any event) | 100.00% | 100.00% (=) | 100.00% (=) | 100.00% (=) | 100.00% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) |
| Legit events with friction | 100.00% | 100.00% (=) | 100.00% (=) | 100.00% (=) | 100.00% (=) |
| Legit mean friction (0-5) | 2.0841 | 2.0879 (+0.0038) | 2.0879 (+0.0038) | 2.0879 (+0.0038) | 3.0343 (+0.9502) |
| Legit events denied | 19 | 19 (=) | 19 (=) | 19 (=) | 19 (=) |
| Legit events sent to review | 12 | 12 (=) | 12 (=) | 12 (=) | 12 (=) |
| Pix held by the new-account limit | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| Legit Pix held by the new-account limit | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| OTP suspensions (failed face on profile change) | 0 | 0 (=) | 0 (=) | 0 (=) | 11 (+11) |
| Legit events moved off OTP by a suspension | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| Estimated cost per 1k events (BRL) | 504.0836 | 502.0696 (-2.014) | 502.0696 (-2.014) | 502.0696 (-2.014) | 1075.4078 (+571.3242) |

## By scenario: account_takeover

| Metric | rules-v1+policy-v1 | rules-v2+policy-v1 | rules-v3+policy-v1 | rules-v3+policy-v3 | rules-v3+policy-v4 |
|---|---|---|---|---|---|
| Fraud events stopped (attack matrix) | 53.03% | 75.00% (+21.97 pp) | 75.00% (+21.97 pp) | 75.00% (+21.97 pp) | 75.76% (+22.73 pp) |
| Attacks stopped (any event, attack matrix) | 95.83% | 100.00% (+4.17 pp) | 100.00% (+4.17 pp) | 100.00% (+4.17 pp) | 100.00% (+4.17 pp) |
| Fraud value not stopped (BRL) | 94780.0800 | 22861.7900 (-71918.29) | 22861.7900 (-71918.29) | 22861.7900 (-71918.29) | 18365.0700 (-76415.01) |
| Fraud events challenged or blocked (any step-up) | 100.00% | 100.00% (=) | 100.00% (=) | 100.00% (=) | 100.00% (=) |
| Attacks challenged or blocked (any event) | 100.00% | 100.00% (=) | 100.00% (=) | 100.00% (=) | 100.00% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) |
| Legit events with friction | - | - | - | - | - |
| Legit mean friction (0-5) | - | - | - | - | - |
| Legit events denied | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| Legit events sent to review | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| Pix held by the new-account limit | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| Legit Pix held by the new-account limit | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| OTP suspensions (failed face on profile change) | 0 | 0 (=) | 0 (=) | 0 (=) | 1 (+1) |
| Legit events moved off OTP by a suspension | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| Estimated cost per 1k events (BRL) | 639.5068 | 637.1159 (-2.3909) | 637.1159 (-2.3909) | 637.1159 (-2.3909) | 650.5561 (+11.0493) |

## By scenario: credit_abuse

| Metric | rules-v1+policy-v1 | rules-v2+policy-v1 | rules-v3+policy-v1 | rules-v3+policy-v3 | rules-v3+policy-v4 |
|---|---|---|---|---|---|
| Fraud events stopped (attack matrix) | 95.70% | 100.00% (+4.30 pp) | 100.00% (+4.30 pp) | 100.00% (+4.30 pp) | 100.00% (+4.30 pp) |
| Attacks stopped (any event, attack matrix) | 100.00% | 100.00% (=) | 100.00% (=) | 100.00% (=) | 100.00% (=) |
| Fraud value not stopped (BRL) | 54016.7300 | 0.0000 (-54016.73) | 0.0000 (-54016.73) | 0.0000 (-54016.73) | 0.0000 (-54016.73) |
| Fraud events challenged or blocked (any step-up) | 100.00% | 100.00% (=) | 100.00% (=) | 100.00% (=) | 100.00% (=) |
| Attacks challenged or blocked (any event) | 100.00% | 100.00% (=) | 100.00% (=) | 100.00% (=) | 100.00% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) |
| Legit events with friction | - | - | - | - | - |
| Legit mean friction (0-5) | - | - | - | - | - |
| Legit events denied | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| Legit events sent to review | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| Pix held by the new-account limit | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| Legit Pix held by the new-account limit | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| OTP suspensions (failed face on profile change) | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| Legit events moved off OTP by a suspension | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| Estimated cost per 1k events (BRL) | 456.9548 | 428.2796 (-28.6752) | 428.2796 (-28.6752) | 428.2796 (-28.6752) | 428.2796 (-28.6752) |

## By scenario: legitimate

| Metric | rules-v1+policy-v1 | rules-v2+policy-v1 | rules-v3+policy-v1 | rules-v3+policy-v3 | rules-v3+policy-v4 |
|---|---|---|---|---|---|
| Fraud events stopped (attack matrix) | - | - | - | - | - |
| Attacks stopped (any event, attack matrix) | - | - | - | - | - |
| Fraud value not stopped (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) |
| Fraud events challenged or blocked (any step-up) | - | - | - | - | - |
| Attacks challenged or blocked (any event) | - | - | - | - | - |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) |
| Legit events with friction | 37.07% | 37.18% (+0.11 pp) | 36.27% (-0.80 pp) | 35.94% (-1.13 pp) | 35.94% (-1.13 pp) |
| Legit mean friction (0-5) | 0.4787 | 0.481 (+0.0023) | 0.469 (-0.0097) | 0.4624 (-0.0163) | 0.4863 (+0.0076) |
| Legit events denied | 618 | 620 (+2) | 620 (+2) | 620 (+2) | 620 (+2) |
| Legit events sent to review | 43 | 43 (=) | 43 (=) | 43 (=) | 43 (=) |
| Pix held by the new-account limit | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| Legit Pix held by the new-account limit | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| OTP suspensions (failed face on profile change) | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| Legit events moved off OTP by a suspension | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| Estimated cost per 1k events (BRL) | 432.5072 | 432.6243 (+0.1171) | 432.4725 (-0.0347) | 432.2988 (-0.2084) | 448.4754 (+15.9682) |

## By scenario: mule_account

| Metric | rules-v1+policy-v1 | rules-v2+policy-v1 | rules-v3+policy-v1 | rules-v3+policy-v3 | rules-v3+policy-v4 |
|---|---|---|---|---|---|
| Fraud events stopped (attack matrix) | 0.70% | 0.70% (=) | 0.70% (=) | 0.70% (=) | 69.23% (+68.53 pp) |
| Attacks stopped (any event, attack matrix) | 7.69% | 7.69% (=) | 7.69% (=) | 7.69% (=) | 100.00% (+92.31 pp) |
| Fraud value not stopped (BRL) | 220059.8500 | 220059.8500 (=) | 220059.8500 (=) | 220059.8500 (=) | 34801.4400 (-185258.41) |
| Fraud events challenged or blocked (any step-up) | 94.41% | 100.00% (+5.59 pp) | 100.00% (+5.59 pp) | 100.00% (+5.59 pp) | 100.00% (+5.59 pp) |
| Attacks challenged or blocked (any event) | 100.00% | 100.00% (=) | 100.00% (=) | 100.00% (=) | 100.00% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) |
| Legit events with friction | - | - | - | - | - |
| Legit mean friction (0-5) | - | - | - | - | - |
| Legit events denied | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| Legit events sent to review | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| Pix held by the new-account limit | 0 | 0 (=) | 0 (=) | 0 (=) | 98 (+98) |
| Legit Pix held by the new-account limit | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| OTP suspensions (failed face on profile change) | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| Legit events moved off OTP by a suspension | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| Estimated cost per 1k events (BRL) | 468.7497 | 652.5448 (+183.7951) | 652.5448 (+183.7951) | 652.5448 (+183.7951) | 494.3783 (+25.6286) |

## By scenario: sim_swap

| Metric | rules-v1+policy-v1 | rules-v2+policy-v1 | rules-v3+policy-v1 | rules-v3+policy-v3 | rules-v3+policy-v4 |
|---|---|---|---|---|---|
| Fraud events stopped (attack matrix) | 8.06% | 16.13% (+8.07 pp) | 16.13% (+8.07 pp) | 16.13% (+8.07 pp) | 62.90% (+54.84 pp) |
| Attacks stopped (any event, attack matrix) | 50.00% | 60.00% (+10.00 pp) | 60.00% (+10.00 pp) | 60.00% (+10.00 pp) | 100.00% (+50.00 pp) |
| Fraud value not stopped (BRL) | 186356.9300 | 152029.1900 (-34327.74) | 152029.1900 (-34327.74) | 152029.1900 (-34327.74) | 0.0000 (-186356.93) |
| Fraud events challenged or blocked (any step-up) | 85.48% | 85.48% (=) | 85.48% (=) | 85.48% (=) | 85.48% (=) |
| Attacks challenged or blocked (any event) | 100.00% | 100.00% (=) | 100.00% (=) | 100.00% (=) | 100.00% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) |
| Legit events with friction | - | - | - | - | - |
| Legit mean friction (0-5) | - | - | - | - | - |
| Legit events denied | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| Legit events sent to review | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| Pix held by the new-account limit | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| Legit Pix held by the new-account limit | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| OTP suspensions (failed face on profile change) | 0 | 0 (=) | 0 (=) | 0 (=) | 10 (+10) |
| Legit events moved off OTP by a suspension | 0 | 0 (=) | 0 (=) | 0 (=) | 0 (=) |
| Estimated cost per 1k events (BRL) | 507.8145 | 557.3387 (+49.5242) | 557.3387 (+49.5242) | 556.4903 (+48.6758) | 843.7306 (+335.9161) |

## Factors asked when a fraud was stepped up

- rules-v1+policy-v1: {'face_biometrics': 48, 'otp_whatsapp': 183, 'transactional_password': 61}
- rules-v2+policy-v1: {'face_biometrics': 90, 'otp_whatsapp': 152, 'transactional_password': 25}
- rules-v3+policy-v1: {'face_biometrics': 90, 'otp_whatsapp': 152, 'transactional_password': 25}
- rules-v3+policy-v3: {'face_biometrics': 90, 'otp_whatsapp': 151, 'transactional_password': 26}
- rules-v3+policy-v4: {'face_biometrics': 90, 'otp_whatsapp': 53, 'transactional_password': 26}

## Factors asked of legitimate users

- rules-v1+policy-v1: {'face_biometrics': 177, 'otp_whatsapp': 4790, 'transactional_password': 21091}
- rules-v2+policy-v1: {'face_biometrics': 185, 'otp_whatsapp': 4849, 'transactional_password': 21100}
- rules-v3+policy-v1: {'face_biometrics': 185, 'otp_whatsapp': 4641, 'transactional_password': 20655}
- rules-v3+policy-v3: {'face_biometrics': 185, 'otp_whatsapp': 4403, 'transactional_password': 20655}
- rules-v3+policy-v4: {'face_biometrics': 1909, 'otp_whatsapp': 2679, 'transactional_password': 20655}

