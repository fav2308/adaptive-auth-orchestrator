# Backtest 2026-12-17: face bureau, policy-v5 (SYNTHETIC data)

How it was produced (ADR-0031, step 5):
```bash
make lake                       # default SYNTHETIC lake: seed 42, synthetic-lake-v4
python -m orchestrator.cli backtest --days 14 \
  --candidate rules-v3:policy-v4 --candidate rules-v3:policy-v5 \
  --attack-matrix attack-matrix-v2 --face-bureau-since 2026-09-17
```
Sensitivity runs: the same, with `--face-bureau-since 2026-12-01` and `2026-03-17`, and with
`--attack-matrix attack-matrix-v1` (a bureau-checked face does not resist credit abuse).

## Reading guide and findings
- `policy-v5` is `policy-v4` plus two product-owner rules (ADR-0031):
  - **F, face instead of review on credit:** a credit request in the manual-review band asks
    for face when the customer's face was checked against the bureau;
  - **C, bureau selfie:** a profile change by a customer without a face takes a selfie checked
    against the bureau instead of manual review.
- The backtest derives "bureau-checked" from the account's opening date: accounts opened since
  the counterfactual go-live (`--face-bureau-since`) were onboarded with the bureau. It assumes
  every customer has a face, so **C is not measured here**; the shadow measures it. (Since
  ADR-0032, `synthetic-lake-v5` models customers without a face: see
  `2026-12-17-face-onboarding.md`.)

### F: the review queue and its cost
Credit requests, 14 days (1,366 requests, 93 credit-abuse events):

| | `policy-v4` | `policy-v5` |
|---|---|---|
| Credit reviews (fraud + legitimate) | 124 (93 + 31) | **33** (2 + 31) |
| Reviews replaced by face | - | 91 (91 fraud, 0 legitimate) |
| Credit fraud stopped (matrix v2) | 100% | 100% |
| Fraud stopped, all use cases | 76.98% | 76.98% |
| Credit factor cost (BRL, 14 days) | 7.95 | 68.62 (+60.67) |
| Cost per 1k events, all use cases (BRL) | 449.25 | 450.08 (+0.84) |

- **Queue.** 6.5 fewer reviews per day (−73% of credit reviews). The analyst's cost is not
  modeled. The added face cost is **R$ 0.67 per review saved** (R$ 60.67 for 91 reviews), so
  F pays for itself if a credit review costs more than that.
- **Legitimate customers.** No legitimate review was replaced: the 31 legitimate credit reviews
  are on accounts older than the go-live. This is the generator's bias, not a property of the
  rule: every credit abuser is a young account and almost every legitimate customer an old one
  (open product-owner item). On real traffic, legitimate young accounts in the review band
  would get face (friction 3) instead of a review (friction 5), a gain for them.
  *Update (ADR-0033):* with legitimate young accounts in `synthetic-lake-v6`, F still replaced
  only 2 legitimate reviews in 90 days; they rarely land in the credit review band
  (`2026-12-17-new-accounts.md`).

### Sensitivity

| Run | Reviews replaced | Credit fraud stopped | Credit fraud value not stopped (BRL) |
|---|---:|---:|---:|
| matrix v2, go-live 2026-09-17 (main) | 91 | 100% | 0.00 |
| matrix v2, go-live 2026-03-17 | 91 | 100% | 0.00 |
| matrix v2, go-live 2026-12-01 | 21 | 100% | 0.00 |
| **matrix v1** (face does not resist), go-live 2026-09-17 | 91 | **2.15%** | **1,488,211.83** |

- **The go-live date** only sets how many accounts are bureau-checked: the gain grows with
  time since the bureau joined, as the customer base renews. With two weeks of go-live
  (2026-12-01), 21 reviews are replaced.
- **The whole benefit rests on decision B** (a bureau-checked face resists credit abuse). If B
  is wrong, F lets almost all credit abuse through: R$ 1.49 million in 14 days, against 0
  today. **The shadow cannot check B**: it has no fraud labels, it only counts decisions. So
  B needs its own evidence before activation, for example a pilot or the bureau's own fraud
  data. Then activation should be gradual, watching credit losses on the accounts that got
  face instead of review (runbook `shadow-policy-v5.md`).
- Weights, attacks, prices and rates are SYNTHETIC: these numbers compare candidates on the
  same events.

---

# Backtest (SYNTHETIC data)

- Window (UTC): 2026-12-05T00:00:00+00:00 .. 2026-12-19T00:00:00+00:00
- Events: 72509 (430 fraud in 58 attacks)
- Features: features-v2, recomputed every 24 h
- Prices: synthetic-2026-12 (same instant for every candidate)
- Attack matrix: attack-matrix-v2 (a step-up stops a fraud only with a factor that resists the attack)
- Face bureau at onboarding (ADR-0031): accounts opened since 2026-09-17 have a bureau-checked face
- Baseline for deltas: rules-v3+policy-v4

## Overall

| Metric | rules-v3+policy-v4 | rules-v3+policy-v5 |
|---|---|---|
| Fraud events stopped (attack matrix) | 76.98% | 76.98% (=) |
| Attacks stopped (any event, attack matrix) | 100.00% | 100.00% (=) |
| Fraud value not stopped (BRL) | 53166.5100 | 53166.5100 (=) |
| Fraud events challenged or blocked (any step-up) | 97.91% | 97.91% (=) |
| Attacks challenged or blocked (any event) | 100.00% | 100.00% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) |
| Legit events with friction | 35.94% | 35.94% (=) |
| Legit mean friction (0-5) | 0.4863 | 0.4863 (=) |
| Legit events denied | 620 | 620 (=) |
| Legit events sent to review | 43 | 43 (=) |
| Pix held by the new-account limit | 98 | 98 (=) |
| Legit Pix held by the new-account limit | 0 | 0 (=) |
| Reviews swapped for face (bureau-checked face) | 0 | 91 (+91) |
| Legit reviews swapped for face | 0 | 0 (=) |
| OTP suspensions (failed face on profile change) | 11 | 11 (=) |
| Legit events moved off OTP by a suspension | 0 | 0 (=) |
| Estimated cost per 1k events (BRL) | 449.2458 | 450.0826 (+0.8368) |

## By use case: credit_request

| Metric | rules-v3+policy-v4 | rules-v3+policy-v5 |
|---|---|---|
| Fraud events stopped (attack matrix) | 100.00% | 100.00% (=) |
| Attacks stopped (any event, attack matrix) | 100.00% | 100.00% (=) |
| Fraud value not stopped (BRL) | 0.0000 | 0.0000 (=) |
| Fraud events challenged or blocked (any step-up) | 100.00% | 100.00% (=) |
| Attacks challenged or blocked (any event) | 100.00% | 100.00% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) |
| Legit events with friction | 100.00% | 100.00% (=) |
| Legit mean friction (0-5) | 1.1406 | 1.1406 (=) |
| Legit events denied | 0 | 0 (=) |
| Legit events sent to review | 31 | 31 (=) |
| Pix held by the new-account limit | 0 | 0 (=) |
| Legit Pix held by the new-account limit | 0 | 0 (=) |
| Reviews swapped for face (bureau-checked face) | 0 | 91 (+91) |
| Legit reviews swapped for face | 0 | 0 (=) |
| OTP suspensions (failed face on profile change) | 0 | 0 (=) |
| Legit events moved off OTP by a suspension | 0 | 0 (=) |
| Estimated cost per 1k events (BRL) | 434.0531 | 478.4672 (+44.4141) |

## By use case: login

| Metric | rules-v3+policy-v4 | rules-v3+policy-v5 |
|---|---|---|
| Fraud events stopped (attack matrix) | 23.81% | 23.81% (=) |
| Attacks stopped (any event, attack matrix) | 21.28% | 21.28% (=) |
| Fraud value not stopped (BRL) | 0.0000 | 0.0000 (=) |
| Fraud events challenged or blocked (any step-up) | 89.29% | 89.29% (=) |
| Attacks challenged or blocked (any event) | 97.87% | 97.87% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) |
| Legit events with friction | 2.96% | 2.96% (=) |
| Legit mean friction (0-5) | 0.074 | 0.074 (=) |
| Legit events denied | 401 | 401 (=) |
| Legit events sent to review | 0 | 0 (=) |
| Pix held by the new-account limit | 0 | 0 (=) |
| Legit Pix held by the new-account limit | 0 | 0 (=) |
| Reviews swapped for face (bureau-checked face) | 0 | 0 (=) |
| Legit reviews swapped for face | 0 | 0 (=) |
| OTP suspensions (failed face on profile change) | 0 | 0 (=) |
| Legit events moved off OTP by a suspension | 0 | 0 (=) |
| Estimated cost per 1k events (BRL) | 428.8515 | 428.8515 (=) |

## By use case: pix

| Metric | rules-v3+policy-v4 | rules-v3+policy-v5 |
|---|---|---|
| Fraud events stopped (attack matrix) | 84.30% | 84.30% (=) |
| Attacks stopped (any event, attack matrix) | 97.87% | 97.87% (=) |
| Fraud value not stopped (BRL) | 53166.5100 | 53166.5100 (=) |
| Fraud events challenged or blocked (any step-up) | 100.00% | 100.00% (=) |
| Attacks challenged or blocked (any event) | 100.00% | 100.00% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) |
| Legit events with friction | 100.00% | 100.00% (=) |
| Legit mean friction (0-5) | 1.1484 | 1.1484 (=) |
| Legit events denied | 200 | 200 (=) |
| Legit events sent to review | 0 | 0 (=) |
| Pix held by the new-account limit | 98 | 98 (=) |
| Legit Pix held by the new-account limit | 0 | 0 (=) |
| Reviews swapped for face (bureau-checked face) | 0 | 0 (=) |
| Legit reviews swapped for face | 0 | 0 (=) |
| OTP suspensions (failed face on profile change) | 0 | 0 (=) |
| Legit events moved off OTP by a suspension | 0 | 0 (=) |
| Estimated cost per 1k events (BRL) | 441.9428 | 441.9428 (=) |

## By use case: profile_change

| Metric | rules-v3+policy-v4 | rules-v3+policy-v5 |
|---|---|---|
| Fraud events stopped (attack matrix) | 100.00% | 100.00% (=) |
| Attacks stopped (any event, attack matrix) | 100.00% | 100.00% (=) |
| Fraud value not stopped (BRL) | 0.0000 | 0.0000 (=) |
| Fraud events challenged or blocked (any step-up) | 100.00% | 100.00% (=) |
| Attacks challenged or blocked (any event) | 100.00% | 100.00% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) |
| Legit events with friction | 100.00% | 100.00% (=) |
| Legit mean friction (0-5) | 3.0343 | 3.0343 (=) |
| Legit events denied | 19 | 19 (=) |
| Legit events sent to review | 12 | 12 (=) |
| Pix held by the new-account limit | 0 | 0 (=) |
| Legit Pix held by the new-account limit | 0 | 0 (=) |
| Reviews swapped for face (bureau-checked face) | 0 | 0 (=) |
| Legit reviews swapped for face | 0 | 0 (=) |
| OTP suspensions (failed face on profile change) | 11 | 11 (=) |
| Legit events moved off OTP by a suspension | 0 | 0 (=) |
| Estimated cost per 1k events (BRL) | 1075.4078 | 1075.4078 (=) |

## By scenario: account_takeover

| Metric | rules-v3+policy-v4 | rules-v3+policy-v5 |
|---|---|---|
| Fraud events stopped (attack matrix) | 75.76% | 75.76% (=) |
| Attacks stopped (any event, attack matrix) | 100.00% | 100.00% (=) |
| Fraud value not stopped (BRL) | 18365.0700 | 18365.0700 (=) |
| Fraud events challenged or blocked (any step-up) | 100.00% | 100.00% (=) |
| Attacks challenged or blocked (any event) | 100.00% | 100.00% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) |
| Legit events with friction | - | - |
| Legit mean friction (0-5) | - | - |
| Legit events denied | 0 | 0 (=) |
| Legit events sent to review | 0 | 0 (=) |
| Pix held by the new-account limit | 0 | 0 (=) |
| Legit Pix held by the new-account limit | 0 | 0 (=) |
| Reviews swapped for face (bureau-checked face) | 0 | 0 (=) |
| Legit reviews swapped for face | 0 | 0 (=) |
| OTP suspensions (failed face on profile change) | 1 | 1 (=) |
| Legit events moved off OTP by a suspension | 0 | 0 (=) |
| Estimated cost per 1k events (BRL) | 650.5561 | 650.5561 (=) |

## By scenario: credit_abuse

| Metric | rules-v3+policy-v4 | rules-v3+policy-v5 |
|---|---|---|
| Fraud events stopped (attack matrix) | 100.00% | 100.00% (=) |
| Attacks stopped (any event, attack matrix) | 100.00% | 100.00% (=) |
| Fraud value not stopped (BRL) | 0.0000 | 0.0000 (=) |
| Fraud events challenged or blocked (any step-up) | 100.00% | 100.00% (=) |
| Attacks challenged or blocked (any event) | 100.00% | 100.00% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) |
| Legit events with friction | - | - |
| Legit mean friction (0-5) | - | - |
| Legit events denied | 0 | 0 (=) |
| Legit events sent to review | 0 | 0 (=) |
| Pix held by the new-account limit | 0 | 0 (=) |
| Legit Pix held by the new-account limit | 0 | 0 (=) |
| Reviews swapped for face (bureau-checked face) | 0 | 91 (+91) |
| Legit reviews swapped for face | 0 | 0 (=) |
| OTP suspensions (failed face on profile change) | 0 | 0 (=) |
| Legit events moved off OTP by a suspension | 0 | 0 (=) |
| Estimated cost per 1k events (BRL) | 428.2796 | 1080.6419 (+652.3623) |

## By scenario: legitimate

| Metric | rules-v3+policy-v4 | rules-v3+policy-v5 |
|---|---|---|
| Fraud events stopped (attack matrix) | - | - |
| Attacks stopped (any event, attack matrix) | - | - |
| Fraud value not stopped (BRL) | 0.0000 | 0.0000 (=) |
| Fraud events challenged or blocked (any step-up) | - | - |
| Attacks challenged or blocked (any event) | - | - |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) |
| Legit events with friction | 35.94% | 35.94% (=) |
| Legit mean friction (0-5) | 0.4863 | 0.4863 (=) |
| Legit events denied | 620 | 620 (=) |
| Legit events sent to review | 43 | 43 (=) |
| Pix held by the new-account limit | 0 | 0 (=) |
| Legit Pix held by the new-account limit | 0 | 0 (=) |
| Reviews swapped for face (bureau-checked face) | 0 | 0 (=) |
| Legit reviews swapped for face | 0 | 0 (=) |
| OTP suspensions (failed face on profile change) | 0 | 0 (=) |
| Legit events moved off OTP by a suspension | 0 | 0 (=) |
| Estimated cost per 1k events (BRL) | 448.4754 | 448.4754 (=) |

## By scenario: mule_account

| Metric | rules-v3+policy-v4 | rules-v3+policy-v5 |
|---|---|---|
| Fraud events stopped (attack matrix) | 69.23% | 69.23% (=) |
| Attacks stopped (any event, attack matrix) | 100.00% | 100.00% (=) |
| Fraud value not stopped (BRL) | 34801.4400 | 34801.4400 (=) |
| Fraud events challenged or blocked (any step-up) | 100.00% | 100.00% (=) |
| Attacks challenged or blocked (any event) | 100.00% | 100.00% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) |
| Legit events with friction | - | - |
| Legit mean friction (0-5) | - | - |
| Legit events denied | 0 | 0 (=) |
| Legit events sent to review | 0 | 0 (=) |
| Pix held by the new-account limit | 98 | 98 (=) |
| Legit Pix held by the new-account limit | 0 | 0 (=) |
| Reviews swapped for face (bureau-checked face) | 0 | 0 (=) |
| Legit reviews swapped for face | 0 | 0 (=) |
| OTP suspensions (failed face on profile change) | 0 | 0 (=) |
| Legit events moved off OTP by a suspension | 0 | 0 (=) |
| Estimated cost per 1k events (BRL) | 494.3783 | 494.3783 (=) |

## By scenario: sim_swap

| Metric | rules-v3+policy-v4 | rules-v3+policy-v5 |
|---|---|---|
| Fraud events stopped (attack matrix) | 62.90% | 62.90% (=) |
| Attacks stopped (any event, attack matrix) | 100.00% | 100.00% (=) |
| Fraud value not stopped (BRL) | 0.0000 | 0.0000 (=) |
| Fraud events challenged or blocked (any step-up) | 85.48% | 85.48% (=) |
| Attacks challenged or blocked (any event) | 100.00% | 100.00% (=) |
| Fraud value allowed (BRL) | 0.0000 | 0.0000 (=) |
| Legit events with friction | - | - |
| Legit mean friction (0-5) | - | - |
| Legit events denied | 0 | 0 (=) |
| Legit events sent to review | 0 | 0 (=) |
| Pix held by the new-account limit | 0 | 0 (=) |
| Legit Pix held by the new-account limit | 0 | 0 (=) |
| Reviews swapped for face (bureau-checked face) | 0 | 0 (=) |
| Legit reviews swapped for face | 0 | 0 (=) |
| OTP suspensions (failed face on profile change) | 10 | 10 (=) |
| Legit events moved off OTP by a suspension | 0 | 0 (=) |
| Estimated cost per 1k events (BRL) | 843.7306 | 843.7306 (=) |

## Factors asked when a fraud was stepped up

- rules-v3+policy-v4: {'face_biometrics': 90, 'otp_whatsapp': 53, 'transactional_password': 26}
- rules-v3+policy-v5: {'face_biometrics': 181, 'otp_whatsapp': 53, 'transactional_password': 26}

## Factors asked of legitimate users

- rules-v3+policy-v4: {'face_biometrics': 1909, 'otp_whatsapp': 2679, 'transactional_password': 20655}
- rules-v3+policy-v5: {'face_biometrics': 1909, 'otp_whatsapp': 2679, 'transactional_password': 20655}

