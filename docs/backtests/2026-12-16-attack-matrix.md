# Backtest 2026-12-16: attack x factor matrix (SYNTHETIC data)

How it was produced (ADR-0025):
```bash
make lake                       # default SYNTHETIC lake: seed 42, synthetic-lake-v3, ends 2026-12-15
python -m orchestrator.cli backtest --days 14   # default candidates, attack-matrix-v1
```

## Reading guide and findings
- Until now a fraud counted as intercepted as soon as it was not simply allowed: **any step-up
  counted**. With `attack-matrix-v1` a fraud is **stopped** only when it is denied, sent to
  review, or stepped up with a factor that resists that attack. The old metric stays in the
  report as "challenged or blocked".
- Matrix v1 (product decisions): a takeover defeats the password and OTP (fake call center);
  a SIM swap defeats the password and OTP; a mule account and credit abuse defeat every factor,
  biometrics included (no face-bureau check at onboarding yet).
- **With `rules-v3` + `policy-v3`, 47.21% of fraud events are stopped, not 97.91%.**
  R$ 394,950.83 of R$ 2,351,170.02 in fraud value goes through a factor the attacker defeats
  (nothing is simply allowed).
- By attack, for `rules-v3` + `policy-v3`:

| Attack | Fraud events | Stopped | Value not stopped (BRL) | Factors asked |
|---|---|---|---|---|
| account_takeover | 132 | 99 (75.0%) | 22,861.79 | face 39, WhatsApp OTP 30, password 3 |
| sim_swap | 62 | 10 (16.1%) | 152,029.19 | face 10, WhatsApp OTP 29, password 14 |
| mule_account | 143 | 1 (0.7%) | 220,059.85 | face 41, WhatsApp OTP 92, password 9 |
| credit_abuse | 93 | 93 (100%) | 0.00 | none (all sent to review) |

- What comes next in block 2: the SIM-change check (SIM swap), no OTP after a recent profile
  change, and the new-account Pix limit with manual review (mule accounts).
- Weights, attacks and outage rates are SYNTHETIC: these numbers compare candidates on the
  same events.

---

# Backtest (SYNTHETIC data)

- Window (UTC): 2026-12-04T00:00:00+00:00 .. 2026-12-18T00:00:00+00:00
- Events: 72509 (430 fraud in 58 attacks)
- Features: features-v2, recomputed every 24 h
- Prices: synthetic-2026-12 (same instant for every candidate)
- Attack matrix: attack-matrix-v1 (a step-up stops a fraud only with a factor that resists the attack)
- Baseline for deltas: rules-v1+policy-v1

## Overall

| Metric | rules-v1+policy-v1 | rules-v2+policy-v1 | rules-v3+policy-v1 | rules-v3+policy-v3 |
|---|---|---|---|---|
| Fraud events stopped (attack matrix) | 38.37% | 47.21% (+8.84 pp) | 47.21% (+8.84 pp) | 47.21% (+8.84 pp) |
| Attacks stopped (any event, attack matrix) | 68.97% | 72.41% (+3.44 pp) | 72.41% (+3.44 pp) | 72.41% (+3.44 pp) |
| Fraud value not stopped (BRL) | 555213.5900 | 394950.8300 (-160262.76) | 394950.8300 (-160262.76) | 394950.8300 (-160262.76) |
| Fraud events challenged or blocked (any step-up) | 96.05% | 97.91% (+1.86 pp) | 97.91% (+1.86 pp) | 97.91% (+1.86 pp) |
| Attacks challenged or blocked (any event) | 100.00% | 100.00% (=) | 100.00% (=) | 100.00% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) |
| Legit events with friction | 37.07% | 37.18% (+0.11 pp) | 36.27% (-0.80 pp) | 35.94% (-1.13 pp) |
| Legit mean friction (0-5) | 0.4787 | 0.481 (+0.0023) | 0.469 (-0.0097) | 0.4624 (-0.0163) |
| Legit events denied | 618 | 620 (+2) | 620 (+2) | 620 (+2) |
| Legit events sent to review | 43 | 43 (=) | 43 (=) | 43 (=) |
| Estimated cost per 1k events (BRL) | 433.0513 | 433.5314 (+0.4801) | 433.3805 (+0.3292) | 433.2071 (+0.1558) |

## By use case: credit_request

| Metric | rules-v1+policy-v1 | rules-v2+policy-v1 | rules-v3+policy-v1 | rules-v3+policy-v3 |
|---|---|---|---|---|
| Fraud events stopped (attack matrix) | 95.70% | 100.00% (+4.30 pp) | 100.00% (+4.30 pp) | 100.00% (+4.30 pp) |
| Attacks stopped (any event, attack matrix) | 100.00% | 100.00% (=) | 100.00% (=) | 100.00% (=) |
| Fraud value not stopped (BRL) | 54016.7300 | 0.0000 (-54016.73) | 0.0000 (-54016.73) | 0.0000 (-54016.73) |
| Fraud events challenged or blocked (any step-up) | 100.00% | 100.00% (=) | 100.00% (=) | 100.00% (=) |
| Attacks challenged or blocked (any event) | 100.00% | 100.00% (=) | 100.00% (=) | 100.00% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) |
| Legit events with friction | 100.00% | 100.00% (=) | 100.00% (=) | 100.00% (=) |
| Legit mean friction (0-5) | 1.1335 | 1.1398 (+0.0063) | 1.1398 (+0.0063) | 1.1398 (+0.0063) |
| Legit events denied | 0 | 0 (=) | 0 (=) | 0 (=) |
| Legit events sent to review | 31 | 31 (=) | 31 (=) | 31 (=) |
| Estimated cost per 1k events (BRL) | 434.1643 | 432.5201 (-1.6442) | 432.5201 (-1.6442) | 432.5201 (-1.6442) |

## By use case: login

| Metric | rules-v1+policy-v1 | rules-v2+policy-v1 | rules-v3+policy-v1 | rules-v3+policy-v3 |
|---|---|---|---|---|
| Fraud events stopped (attack matrix) | 9.52% | 23.81% (+14.29 pp) | 23.81% (+14.29 pp) | 23.81% (+14.29 pp) |
| Attacks stopped (any event, attack matrix) | 8.51% | 21.28% (+12.77 pp) | 21.28% (+12.77 pp) | 21.28% (+12.77 pp) |
| Fraud value not stopped (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) |
| Fraud events challenged or blocked (any step-up) | 79.76% | 89.29% (+9.53 pp) | 89.29% (+9.53 pp) | 89.29% (+9.53 pp) |
| Attacks challenged or blocked (any event) | 80.85% | 97.87% (+17.02 pp) | 97.87% (+17.02 pp) | 97.87% (+17.02 pp) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) |
| Legit events with friction | 4.67% | 4.83% (+0.16 pp) | 3.46% (-1.21 pp) | 2.96% (-1.71 pp) |
| Legit mean friction (0-5) | 0.1004 | 0.1021 (+0.0017) | 0.084 (-0.0164) | 0.074 (-0.0264) |
| Legit events denied | 401 | 401 (=) | 401 (=) | 401 (=) |
| Legit events sent to review | 0 | 0 (=) | 0 (=) | 0 (=) |
| Estimated cost per 1k events (BRL) | 428.6518 | 428.8631 (+0.2113) | 428.6335 (-0.0183) | 428.3698 (-0.282) |

## By use case: pix

| Metric | rules-v1+policy-v1 | rules-v2+policy-v1 | rules-v3+policy-v1 | rules-v3+policy-v3 |
|---|---|---|---|---|
| Fraud events stopped (attack matrix) | 19.28% | 29.15% (+9.87 pp) | 29.15% (+9.87 pp) | 29.15% (+9.87 pp) |
| Attacks stopped (any event, attack matrix) | 40.43% | 55.32% (+14.89 pp) | 55.32% (+14.89 pp) | 55.32% (+14.89 pp) |
| Fraud value not stopped (BRL) | 501196.8600 | 394950.8300 (-106246.03) | 394950.8300 (-106246.03) | 394950.8300 (-106246.03) |
| Fraud events challenged or blocked (any step-up) | 100.00% | 100.00% (=) | 100.00% (=) | 100.00% (=) |
| Attacks challenged or blocked (any event) | 100.00% | 100.00% (=) | 100.00% (=) | 100.00% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) |
| Legit events with friction | 100.00% | 100.00% (=) | 100.00% (=) | 100.00% (=) |
| Legit mean friction (0-5) | 1.1449 | 1.148 (+0.0031) | 1.148 (+0.0031) | 1.148 (+0.0031) |
| Legit events denied | 198 | 200 (+2) | 200 (+2) | 200 (+2) |
| Legit events sent to review | 0 | 0 (=) | 0 (=) | 0 (=) |
| Estimated cost per 1k events (BRL) | 436.6384 | 438.0564 (+1.418) | 438.0564 (+1.418) | 438.0564 (+1.418) |

## By use case: profile_change

| Metric | rules-v1+policy-v1 | rules-v2+policy-v1 | rules-v3+policy-v1 | rules-v3+policy-v3 |
|---|---|---|---|---|
| Fraud events stopped (attack matrix) | 83.33% | 83.33% (=) | 83.33% (=) | 83.33% (=) |
| Attacks stopped (any event, attack matrix) | 83.33% | 83.33% (=) | 83.33% (=) | 83.33% (=) |
| Fraud value not stopped (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) |
| Fraud events challenged or blocked (any step-up) | 100.00% | 100.00% (=) | 100.00% (=) | 100.00% (=) |
| Attacks challenged or blocked (any event) | 100.00% | 100.00% (=) | 100.00% (=) | 100.00% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) |
| Legit events with friction | 100.00% | 100.00% (=) | 100.00% (=) | 100.00% (=) |
| Legit mean friction (0-5) | 2.0841 | 2.0879 (+0.0038) | 2.0879 (+0.0038) | 2.0879 (+0.0038) |
| Legit events denied | 19 | 19 (=) | 19 (=) | 19 (=) |
| Legit events sent to review | 12 | 12 (=) | 12 (=) | 12 (=) |
| Estimated cost per 1k events (BRL) | 504.0836 | 502.0696 (-2.014) | 502.0696 (-2.014) | 502.0696 (-2.014) |

## By scenario: account_takeover

| Metric | rules-v1+policy-v1 | rules-v2+policy-v1 | rules-v3+policy-v1 | rules-v3+policy-v3 |
|---|---|---|---|---|
| Fraud events stopped (attack matrix) | 53.03% | 75.00% (+21.97 pp) | 75.00% (+21.97 pp) | 75.00% (+21.97 pp) |
| Attacks stopped (any event, attack matrix) | 95.83% | 100.00% (+4.17 pp) | 100.00% (+4.17 pp) | 100.00% (+4.17 pp) |
| Fraud value not stopped (BRL) | 94780.0800 | 22861.7900 (-71918.29) | 22861.7900 (-71918.29) | 22861.7900 (-71918.29) |
| Fraud events challenged or blocked (any step-up) | 100.00% | 100.00% (=) | 100.00% (=) | 100.00% (=) |
| Attacks challenged or blocked (any event) | 100.00% | 100.00% (=) | 100.00% (=) | 100.00% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) |
| Legit events with friction | - | - | - | - |
| Legit mean friction (0-5) | - | - | - | - |
| Legit events denied | 0 | 0 (=) | 0 (=) | 0 (=) |
| Legit events sent to review | 0 | 0 (=) | 0 (=) | 0 (=) |
| Estimated cost per 1k events (BRL) | 639.5068 | 637.1159 (-2.3909) | 637.1159 (-2.3909) | 637.1159 (-2.3909) |

## By scenario: credit_abuse

| Metric | rules-v1+policy-v1 | rules-v2+policy-v1 | rules-v3+policy-v1 | rules-v3+policy-v3 |
|---|---|---|---|---|
| Fraud events stopped (attack matrix) | 95.70% | 100.00% (+4.30 pp) | 100.00% (+4.30 pp) | 100.00% (+4.30 pp) |
| Attacks stopped (any event, attack matrix) | 100.00% | 100.00% (=) | 100.00% (=) | 100.00% (=) |
| Fraud value not stopped (BRL) | 54016.7300 | 0.0000 (-54016.73) | 0.0000 (-54016.73) | 0.0000 (-54016.73) |
| Fraud events challenged or blocked (any step-up) | 100.00% | 100.00% (=) | 100.00% (=) | 100.00% (=) |
| Attacks challenged or blocked (any event) | 100.00% | 100.00% (=) | 100.00% (=) | 100.00% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) |
| Legit events with friction | - | - | - | - |
| Legit mean friction (0-5) | - | - | - | - |
| Legit events denied | 0 | 0 (=) | 0 (=) | 0 (=) |
| Legit events sent to review | 0 | 0 (=) | 0 (=) | 0 (=) |
| Estimated cost per 1k events (BRL) | 456.9548 | 428.2796 (-28.6752) | 428.2796 (-28.6752) | 428.2796 (-28.6752) |

## By scenario: legitimate

| Metric | rules-v1+policy-v1 | rules-v2+policy-v1 | rules-v3+policy-v1 | rules-v3+policy-v3 |
|---|---|---|---|---|
| Fraud events stopped (attack matrix) | - | - | - | - |
| Attacks stopped (any event, attack matrix) | - | - | - | - |
| Fraud value not stopped (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) |
| Fraud events challenged or blocked (any step-up) | - | - | - | - |
| Attacks challenged or blocked (any event) | - | - | - | - |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) |
| Legit events with friction | 37.07% | 37.18% (+0.11 pp) | 36.27% (-0.80 pp) | 35.94% (-1.13 pp) |
| Legit mean friction (0-5) | 0.4787 | 0.481 (+0.0023) | 0.469 (-0.0097) | 0.4624 (-0.0163) |
| Legit events denied | 618 | 620 (+2) | 620 (+2) | 620 (+2) |
| Legit events sent to review | 43 | 43 (=) | 43 (=) | 43 (=) |
| Estimated cost per 1k events (BRL) | 432.5072 | 432.6243 (+0.1171) | 432.4725 (-0.0347) | 432.2988 (-0.2084) |

## By scenario: mule_account

| Metric | rules-v1+policy-v1 | rules-v2+policy-v1 | rules-v3+policy-v1 | rules-v3+policy-v3 |
|---|---|---|---|---|
| Fraud events stopped (attack matrix) | 0.70% | 0.70% (=) | 0.70% (=) | 0.70% (=) |
| Attacks stopped (any event, attack matrix) | 7.69% | 7.69% (=) | 7.69% (=) | 7.69% (=) |
| Fraud value not stopped (BRL) | 220059.8500 | 220059.8500 (=) | 220059.8500 (=) | 220059.8500 (=) |
| Fraud events challenged or blocked (any step-up) | 94.41% | 100.00% (+5.59 pp) | 100.00% (+5.59 pp) | 100.00% (+5.59 pp) |
| Attacks challenged or blocked (any event) | 100.00% | 100.00% (=) | 100.00% (=) | 100.00% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) |
| Legit events with friction | - | - | - | - |
| Legit mean friction (0-5) | - | - | - | - |
| Legit events denied | 0 | 0 (=) | 0 (=) | 0 (=) |
| Legit events sent to review | 0 | 0 (=) | 0 (=) | 0 (=) |
| Estimated cost per 1k events (BRL) | 468.7497 | 652.5448 (+183.7951) | 652.5448 (+183.7951) | 652.5448 (+183.7951) |

## By scenario: sim_swap

| Metric | rules-v1+policy-v1 | rules-v2+policy-v1 | rules-v3+policy-v1 | rules-v3+policy-v3 |
|---|---|---|---|---|
| Fraud events stopped (attack matrix) | 8.06% | 16.13% (+8.07 pp) | 16.13% (+8.07 pp) | 16.13% (+8.07 pp) |
| Attacks stopped (any event, attack matrix) | 50.00% | 60.00% (+10.00 pp) | 60.00% (+10.00 pp) | 60.00% (+10.00 pp) |
| Fraud value not stopped (BRL) | 186356.9300 | 152029.1900 (-34327.74) | 152029.1900 (-34327.74) | 152029.1900 (-34327.74) |
| Fraud events challenged or blocked (any step-up) | 85.48% | 85.48% (=) | 85.48% (=) | 85.48% (=) |
| Attacks challenged or blocked (any event) | 100.00% | 100.00% (=) | 100.00% (=) | 100.00% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) | 0.0000 (=) | 0.0000 (=) |
| Legit events with friction | - | - | - | - |
| Legit mean friction (0-5) | - | - | - | - |
| Legit events denied | 0 | 0 (=) | 0 (=) | 0 (=) |
| Legit events sent to review | 0 | 0 (=) | 0 (=) | 0 (=) |
| Estimated cost per 1k events (BRL) | 507.8145 | 557.3387 (+49.5242) | 557.3387 (+49.5242) | 556.4903 (+48.6758) |

## Factors asked when a fraud was stepped up

- rules-v1+policy-v1: {'face_biometrics': 48, 'otp_whatsapp': 183, 'transactional_password': 61}
- rules-v2+policy-v1: {'face_biometrics': 90, 'otp_whatsapp': 152, 'transactional_password': 25}
- rules-v3+policy-v1: {'face_biometrics': 90, 'otp_whatsapp': 152, 'transactional_password': 25}
- rules-v3+policy-v3: {'face_biometrics': 90, 'otp_whatsapp': 151, 'transactional_password': 26}

## Factors asked of legitimate users

- rules-v1+policy-v1: {'face_biometrics': 177, 'otp_whatsapp': 4790, 'transactional_password': 21091}
- rules-v2+policy-v1: {'face_biometrics': 185, 'otp_whatsapp': 4849, 'transactional_password': 21100}
- rules-v3+policy-v1: {'face_biometrics': 185, 'otp_whatsapp': 4641, 'transactional_password': 20655}
- rules-v3+policy-v3: {'face_biometrics': 185, 'otp_whatsapp': 4403, 'transactional_password': 20655}

