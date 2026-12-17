# Runbook: policy-v5 in shadow, then activation (ADR-0029, ADR-0031)

Puts `policy-v5` in shadow against `policy-v4`, measures it for at least 14 days and activates
it only when every criterion passes **and** decision B has its own evidence (see step 5).
Everything here is SYNTHETIC: simulated providers and bureau, public demo keys, synthetic
prices. Backtest: [`docs/backtests/2026-12-17-face-bureau.md`](../backtests/2026-12-17-face-bureau.md).

## What policy-v5 changes
`policy-v4` plus two rules (ADR-0031):
- **F, face instead of review on credit.** A credit request in the manual-review band asks for
  face 1:1 when the customer's face was checked against the bureau at onboarding. A pass
  allows; a failure goes to manual review. Degraded signals, security-floor blocks (KYC) and
  faces never checked keep the review.
- **C, bureau selfie.** A profile change by a customer without an enrolled face takes a selfie
  checked against the face bureau (R$ 0.90) instead of manual review. A pass enrolls the face
  as bureau-checked and the change goes on; a failure goes to manual review.

Both replace a manual review with a face challenge. The shadow report counts them apart, as
`review_to_face`, and **not** as `more_permissive`. A review that becomes any other laxer
decision still fails the `no_more_permissive` criterion.

## What the shadow does and does not do
- It runs the whole v5 path on every decision, including the enrollment lookup on credit
  reviews. The result goes only to the audit trail, the lake and `/inspect`.
- It never opens a challenge, calls the bureau or enrolls a face. So it measures **how many**
  reviews v5 replaces and what the faces would cost. It does not measure how many would pass,
  or whether the fraud among them would be stopped.

## 1. Prepare (once)
Postgres and Redis running, `AAO_STORAGE_BACKEND=postgres`, `AAO_IDEMPOTENCY_BACKEND=redis`,
and `policy-v4` active (runbook `shadow-policy-v4.md`).
```bash
make seed    # registers policy-v5 as a draft, the bureau price synthetic-bureau-2026-12
python -m orchestrator.cli policies list     # policy-v4 active, policy-v5 draft
```
- The bureau's price and SLA apply from 2026-12-17 (`synthetic-bureau-2026-12`,
  `synthetic-sla-2026-12b`). Before that, C is not offered: the customer goes to review.
- Check the decision budget with v5 in shadow:
  ```bash
  python -m orchestrator.cli providers load-check --active policy-v4 --shadow policy-v5
  ```
  SYNTHETIC reference: p95 164 ms (< 300 ms), 1,000 decisions, 50 at a time.

## 2. Shadow v5
```bash
python -m orchestrator.cli policies shadow policy-v5 --approved-by <product-owner>
```
Running processes pick it up within `AAO_CATALOG_REFRESH_SECONDS` (30 s). The 14 days count
from the first shadowed decision in the lake.

## 3. Demo traffic (local)
Open `http://localhost:8000/inspect`. A replaced review shows as
`policy-v5: … (revisão → face)`.

| Case | Subject / device / use case | v4 (decides) | v5 (shadow) |
|---|---|---|---|
| F | `subj-demo-bureau-checked`, `dev-demo-emulator-rooted`, credit | `manual_review` | face, `FACE_INSTEAD_OF_REVIEW`, `review_to_face` |
| F, face not checked | `subj-demo-regular`, `dev-demo-emulator-rooted`, credit | `manual_review` | `manual_review`, `none` |
| F, KYC rejected | `subj-demo-kyc-rejected`, credit | `manual_review` | `manual_review`, `none` |
| C | `subj-demo-no-face`, profile change | `manual_review`, `FACE_NOT_ENROLLED` | `face_bureau_match`, `BUREAU_SELFIE_WITHOUT_FACE`, `review_to_face` |

An account opened since `AAO_FACE_ONBOARDING_SINCE` must have a bureau-checked face (ADR-0032).
If it has no face, it goes to review in both policies, with `NEW_ACCOUNT_FACE_INCONSISTENT`,
and is never offered a selfie.

With curl (the key is public and SYNTHETIC):
```bash
KEY=aao_democards_demo-cards-app-synthetic-not-secret
EVENT=$(python -c 'import uuid; print(uuid.uuid4())')
curl -s localhost:8000/v1/decisions -H "Authorization: Bearer $KEY" \
  -H "Idempotency-Key: $EVENT" -H 'Content-Type: application/json' \
  -d "{\"event_id\":\"$EVENT\",\"cost_center\":\"CC-4120\",\"business_unit\":\"cards\",
       \"use_case\":\"credit_request\",\"channel\":\"app\",\"subject_id\":\"subj-demo-bureau-checked\",
       \"device_id\":\"dev-demo-emulator-rooted\",\"timestamp\":\"$(date -u +%Y-%m-%dT%H:%M:%SZ)\"}"; echo
```

## 4. Monitor (daily)
```bash
make lake-export
python -m orchestrator.cli policies shadow-report --lake data/lake --version policy-v5 \
  --review-capacity 40 --json shadow-report-v5.json
```
What to look at:
- **Reviews replaced by face** (section of the same name), per day and per rule
  (`FACE_INSTEAD_OF_REVIEW`, `BUREAU_SELFIE_WITHOUT_FACE`). SYNTHETIC expectation for F:
  about 6.5 per day (backtest). For C, only the shadow knows.
- **Sample them.** Open the listed events in `/inspect`. Every one must be a manual review in
  v4 and a HIGH face (or bureau selfie) in v5, for the right reason code.
- **`more_permissive` must stay at 0.** One case is enough to stop and investigate.
- **Cost.** Each replaced review adds a face (R$ 0.60, synthetic) or a bureau selfie (R$ 0.90).
  The report shows the factor-cost delta. The backtest puts F at R$ 0.67 per review saved.
- **Latency and errors.** v5 adds the enrollment lookup to credit reviews. Watch p95 and
  shadow timeouts (`TimeoutError`) on `credit_request`.

Stop the shadow at any time without effect on customers:
```bash
python -m orchestrator.cli policies unshadow policy-v5 --approved-by <name>
```

## 5. Activation criteria
The report's five criteria (ADR-0029) must pass: 14 days, review capacity, p95 < 300 ms,
`no_more_permissive`, shadow errors < 1%. v5 removes reviews, so `review_capacity` should
pass easily. Then the product owner checks these extra gates, which no report can check:

| Gate | Why |
|---|---|
| **Evidence for decision B** (a pilot, or the bureau's fraud data) that a bureau-checked face stops credit abuse | The whole gain of F rests on it. If B is wrong, the backtest lets R$ 1.49 million of credit abuse through in 14 days, against 0 today. The shadow has no fraud labels and cannot check it |
| Bureau contract signed, DPIA and legal basis for biometrics (LGPD) | Real sensitive personal data; the repository only has the simulator |
| The sample of `review_to_face` events looks right | The reason codes and inputs match the rules |

Then:
```bash
python -m orchestrator.cli policies activate policy-v5 --approved-by <product-owner>
```
`policy-v4` becomes `retired`.

## 6. After activation (first 14 days, daily)
- **Credit losses** on requests that got face instead of review (`FACE_INSTEAD_OF_REVIEW` in
  the decision's reason codes): a chargeback or default there is the first sign that B fails.
- **Challenges.** The face and selfie pass rates, failures that went back to review, and
  `FACE_ENROLLMENT_FAILED` (a pass whose enrollment failed: that customer is asked again).
- **Bureau SLA and cost.**
  - `providers sla-report` for `face-bureau-sim` / `face_bureau_match` (ADR-0030).
  - Showback of `face_bureau_match` per cost center: it is billed to whoever triggered it.
- **Review queue** (`review` CLI): it should shrink by roughly the replaced reviews.
- **Rollback.** It takes effect within the refresh interval:
  `python -m orchestrator.cli policies activate policy-v4 --approved-by <product-owner>`.
  Faces enrolled by a bureau selfie stay enrolled, and that is intended: they were checked.

## Known limits
- **No partial rollout.** Activation applies to every consumer at once, so the pilot that
  gives evidence for B has to happen before it.
- **C is not in the backtest.** The backtest assumes every customer has a face. The shadow
  counts the selfies offered, not their pass rate.
- **Generator bias.** The synthetic generator makes every credit abuser a young account. That
  is why "0 legitimate reviews replaced" says nothing about real traffic.
- **Enrollment writes** are recorded in the challenge's audit entry, not as `provider_calls`
  rows. Their latency is not in the SLA report.
