# Backtest 2026-12-17: customers without a face, bureau selfie (SYNTHETIC data)

How it was produced (ADR-0032, decision D-i):
```bash
python -m orchestrator.cli lake generate --end-date 2026-12-17 --overwrite  # synthetic-lake-v5
python -m orchestrator.cli backtest --days 14 \
  --candidate rules-v3:policy-v4 --candidate rules-v3:policy-v5 \
  --attack-matrix attack-matrix-v3 --face-bureau-since 2026-09-17
```
Also run with `--days 90` and with `--attack-matrix attack-matrix-v2`.

## Reading guide and findings
- `synthetic-lake-v5` says who has a face: every account opened since onboarding enrolled a
  bureau-checked face has one, and 5% of older accounts have none (SYNTHETIC placeholder:
  2,511 of 50,163 subjects). Every other column is as in `synthetic-lake-v4`, so the numbers
  for decision F match `2026-12-17-face-bureau.md`.
- `policy-v4` sends a profile change by a customer without a face to manual review
  (ADR-0027). `policy-v5` asks for a bureau selfie instead (ADR-0031 C). A selfie that passes
  enrolls the face, so the next profile change asks for face 1:1.

### C: profile changes by customers without a face

| | 14 days | 90 days |
|---|---:|---:|
| Reviews for no face under `policy-v4` (legitimate) | 75 (75) | 566 (563) |
| Bureau selfies under `policy-v5` (legitimate) | 70 (70) | 429 (426) |
| Of those reviews, later ones replaced by face 1:1 after the selfie | 5 | 137 |
| Selfies failed for good (to manual review) | 0 | 3 (all SIM swap) |
| Legitimate profile-change reviews, `policy-v4` → `policy-v5` | 87 → 12 | 633 → 70 |
| Profile-change factor cost, added (BRL) | +68.28 | +489.36 |
| Added cost per review saved (BRL) | 0.91 | 0.87 |
| Fraud stopped on profile change | 100% → 100% | 100% → 100% |

- **Queue.** C removes every no-face review: about 5 a day in the SYNTHETIC base. Each costs
  about **R$ 0.90** in selfies, so C pays for itself if a profile-change review costs more.
- **Legitimate customers.** Friction 3 (selfie) instead of 5 (review), and none failed for
  good (expected: 0.03³ per customer). Mean friction on profile change (90 days): 3.12 → 3.03.
- **Fraud.** Over 90 days, three SIM-swap profile changes on victims without a face got the
  selfie. They failed it, went to review and were stopped as under `policy-v4`. No fraud was
  let through.
- **Matrix v3 changes nothing here.** It differs from v2 only for mule accounts, and the
  generator's mules never change their profile. It keeps the selfie honest for the day a rule
  offers it on Pix or login.

### Limits
- The 5% rate sets the volume and cost of C linearly; the real share comes from the enrollment
  base. The analyst's cost per review is not modeled.
- The generator has almost no legitimate young accounts (open product-owner item), so new
  accounts without a face (ADR-0032 inconsistency) do not occur here.
- Weights, attacks, prices and rates are SYNTHETIC: these numbers compare candidates on the
  same events.

---

# Backtest (SYNTHETIC data)

- Window (UTC): 2026-12-05T00:00:00+00:00 .. 2026-12-19T00:00:00+00:00
- Events: 72509 (430 fraud in 58 attacks)
- Features: features-v2, recomputed every 24 h
- Prices: synthetic-2026-12 (same instant for every candidate)
- Attack matrix: attack-matrix-v3 (a step-up stops a fraud only with a factor that resists the attack)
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
| Legit mean friction (0-5) | 0.4884 | 0.4863 (-0.0021) |
| Legit events denied | 620 | 620 (=) |
| Legit events sent to review | 118 | 43 (-75) |
| Pix held by the new-account limit | 98 | 98 (=) |
| Legit Pix held by the new-account limit | 0 | 0 (=) |
| Reviews swapped for face (bureau-checked face) | 0 | 91 (+91) |
| Legit reviews swapped for face | 0 | 0 (=) |
| Reviews for no enrolled face | 75 | 0 (-75) |
| Legit reviews for no enrolled face | 75 | 0 (-75) |
| Bureau selfies (no enrolled face) | 0 | 70 (+70) |
| Legit bureau selfies | 0 | 70 (+70) |
| Bureau selfies failed (to manual review) | 0 | 0 (=) |
| OTP suspensions (failed face on profile change) | 11 | 11 (=) |
| Legit events moved off OTP by a suspension | 0 | 0 (=) |
| Estimated cost per 1k events (BRL) | 448.5562 | 450.3346 (+1.7784) |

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
| Reviews for no enrolled face | 0 | 0 (=) |
| Legit reviews for no enrolled face | 0 | 0 (=) |
| Bureau selfies (no enrolled face) | 0 | 0 (=) |
| Legit bureau selfies | 0 | 0 (=) |
| Bureau selfies failed (to manual review) | 0 | 0 (=) |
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
| Reviews for no enrolled face | 0 | 0 (=) |
| Legit reviews for no enrolled face | 0 | 0 (=) |
| Bureau selfies (no enrolled face) | 0 | 0 (=) |
| Legit bureau selfies | 0 | 0 (=) |
| Bureau selfies failed (to manual review) | 0 | 0 (=) |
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
| Reviews for no enrolled face | 0 | 0 (=) |
| Legit reviews for no enrolled face | 0 | 0 (=) |
| Bureau selfies (no enrolled face) | 0 | 0 (=) |
| Legit bureau selfies | 0 | 0 (=) |
| Bureau selfies failed (to manual review) | 0 | 0 (=) |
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
| Legit mean friction (0-5) | 3.1173 | 3.0343 (-0.083) |
| Legit events denied | 19 | 19 (=) |
| Legit events sent to review | 87 | 12 (-75) |
| Pix held by the new-account limit | 0 | 0 (=) |
| Legit Pix held by the new-account limit | 0 | 0 (=) |
| Reviews swapped for face (bureau-checked face) | 0 | 0 (=) |
| Legit reviews swapped for face | 0 | 0 (=) |
| Reviews for no enrolled face | 75 | 0 (-75) |
| Legit reviews for no enrolled face | 75 | 0 (-75) |
| Bureau selfies (no enrolled face) | 0 | 70 (+70) |
| Legit bureau selfies | 0 | 70 (+70) |
| Bureau selfies failed (to manual review) | 0 | 0 (=) |
| OTP suspensions (failed face on profile change) | 11 | 11 (=) |
| Legit events moved off OTP by a suspension | 0 | 0 (=) |
| Estimated cost per 1k events (BRL) | 1048.2030 | 1085.3518 (+37.1488) |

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
| Reviews for no enrolled face | 0 | 0 (=) |
| Legit reviews for no enrolled face | 0 | 0 (=) |
| Bureau selfies (no enrolled face) | 0 | 0 (=) |
| Legit bureau selfies | 0 | 0 (=) |
| Bureau selfies failed (to manual review) | 0 | 0 (=) |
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
| Reviews for no enrolled face | 0 | 0 (=) |
| Legit reviews for no enrolled face | 0 | 0 (=) |
| Bureau selfies (no enrolled face) | 0 | 0 (=) |
| Legit bureau selfies | 0 | 0 (=) |
| Bureau selfies failed (to manual review) | 0 | 0 (=) |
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
| Legit mean friction (0-5) | 0.4884 | 0.4863 (-0.0021) |
| Legit events denied | 620 | 620 (=) |
| Legit events sent to review | 118 | 43 (-75) |
| Pix held by the new-account limit | 0 | 0 (=) |
| Legit Pix held by the new-account limit | 0 | 0 (=) |
| Reviews swapped for face (bureau-checked face) | 0 | 0 (=) |
| Legit reviews swapped for face | 0 | 0 (=) |
| Reviews for no enrolled face | 75 | 0 (-75) |
| Legit reviews for no enrolled face | 75 | 0 (-75) |
| Bureau selfies (no enrolled face) | 0 | 70 (+70) |
| Legit bureau selfies | 0 | 70 (+70) |
| Bureau selfies failed (to manual review) | 0 | 0 (=) |
| OTP suspensions (failed face on profile change) | 0 | 0 (=) |
| Legit events moved off OTP by a suspension | 0 | 0 (=) |
| Estimated cost per 1k events (BRL) | 447.7816 | 448.7289 (+0.9473) |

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
| Reviews for no enrolled face | 0 | 0 (=) |
| Legit reviews for no enrolled face | 0 | 0 (=) |
| Bureau selfies (no enrolled face) | 0 | 0 (=) |
| Legit bureau selfies | 0 | 0 (=) |
| Bureau selfies failed (to manual review) | 0 | 0 (=) |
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
| Reviews for no enrolled face | 0 | 0 (=) |
| Legit reviews for no enrolled face | 0 | 0 (=) |
| Bureau selfies (no enrolled face) | 0 | 0 (=) |
| Legit bureau selfies | 0 | 0 (=) |
| Bureau selfies failed (to manual review) | 0 | 0 (=) |
| OTP suspensions (failed face on profile change) | 10 | 10 (=) |
| Legit events moved off OTP by a suspension | 0 | 0 (=) |
| Estimated cost per 1k events (BRL) | 843.7306 | 843.7306 (=) |

## Factors asked when a fraud was stepped up

- rules-v3+policy-v4: {'face_biometrics': 90, 'otp_whatsapp': 53, 'transactional_password': 26}
- rules-v3+policy-v5: {'face_biometrics': 181, 'otp_whatsapp': 53, 'transactional_password': 26}

## Factors asked of legitimate users

- rules-v3+policy-v4: {'face_biometrics': 1834, 'otp_whatsapp': 2679, 'transactional_password': 20655}
- rules-v3+policy-v5: {'face_biometrics': 1839, 'face_bureau_match': 70, 'otp_whatsapp': 2679, 'transactional_password': 20655}

