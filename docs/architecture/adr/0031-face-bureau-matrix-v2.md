# ADR-0031: Face bureau; matrix v2 makes face resist credit abuse when the enrollment was checked
**Status:** Accepted · **Date:** 2026-12-17

## Context
Matrix v1 (ADR-0025) counts face biometrics as defeated in credit abuse. In the SYNTHETIC lake,
credit abuse is a device farm that opens credit for several new accounts. Onboarding does not
check the enrolled face against any bureau, so the face is the fraudster's own and passes. Today
every credit abuse goes to manual review: nothing gets through, but the review queue (40 a
day, ADR-0029) pays for it. Customers without an enrolled face cannot change their profile in
the app either: every change is a manual review (ADR-0027).

A face bureau checks a selfie in two ways:
- 1:1 against the photo of the identity document;
- 1:N, a search for the same face under other identities (CPFs).

A fraudster using someone else's documents fails the first check. A farm opening many
accounts with one face shows up in the second.

## Decision
Product-owner answers (2026-12-17):
- **A-i. Enrollment provenance only.** Onboarding stays outside the orchestrator. The
  biometrics provider reports whether the enrolled face was checked against the bureau at
  onboarding, and when. A full `account_opening` use case may come later.
- **B. Matrix v2.** Face resists credit abuse when the enrollment was bureau-checked, and
  stays defeated when it was not. A mule account still defeats every factor, because its
  owner cooperates. Takeover and SIM swap are unchanged.
- **C.** A customer without an enrolled face, on a profile change, takes a selfie checked
  1:1 against the bureau instead of going to manual review. If it passes, the face is enrolled
  as bureau-checked and the change goes on. If it fails, manual review, as today.
- **D-i.** Faces enrolled before the bureau stay as they are: no batch re-check.
- **E. SYNTHETIC numbers.**
  - Price: R$ 0.90 per consultation (1:1 plus 1:N), `synthetic-bureau-2026-12`, billed to
    whoever triggered it.
  - Contract: 99.5% availability, p95 600 ms, p99 1200 ms (`synthetic-sla-2026-12b`).
  - The bureau runs in a challenge, outside the 300 ms decision budget.
- **F.** With a bureau-checked enrollment, a credit request that goes to review today could
  ask for face instead. It is measured in shadow (`policy-v5`) before any activation.

Step 1 (this ADR's first change):
- **Port.** `FaceBureauProvider.match(subject_id, capture_reference)` returns
  `FaceBureauMatch`: `matched` (1:1), `other_identities` (1:N, a count, never who) and a
  `provider_reference`.
- **LGPD (rule 9).** The image and the template never enter the orchestrator. The app uploads
  the capture to the provider and sends only its reference.
- **Simulator.** `FaceBureauSimulator` is deterministic: 97% of captures match. Pinned demo
  captures: `capture-demo-bureau-mismatch` and `capture-demo-bureau-duplicate` (the same face
  under 3 other identities). Its latency is calibrated on the contract (ADR-0030).
- **SLA catalog.** A service that joins after the first catalog is required only in catalogs
  valid from the day it joined (`SERVICE_SINCE`). `synthetic-sla-2026-12` stays valid and
  unedited; `synthetic-sla-2026-12b` (from 2026-12-17) adds the bureau.
- **Timeout.** The bureau's own timeout is its p99 (`AAO_FACE_BUREAU_TIMEOUT_MS` overrides).
  With a catalog from before the bureau joined, it falls back to the factor timeout.

Step 2, enrollment provenance:
- The face enrollment lookup returns a `FaceEnrollment`: `enrolled`, plus `bureau_checked_at`,
  when onboarding checked the face against the bureau (`None` if it never did). Only an
  enrolled face can be checked. The port method is now `enrollment(subject_id)`.
- The simulator reports no one as checked by default: every existing customer enrolled
  before the bureau joined (D-i). The demo subject `subj-demo-bureau-checked` was onboarded
  with the bureau on 2026-12-17.
- The decision's `face_enrollment` audit section gains `bureau_checked_at`. The lake's
  `decisions` gains `face_enrolled` and `face_bureau_checked_at`, both `NULL` when no lookup
  ran. `/inspect` shows the provenance under the factor.
- The lookup still runs only where it ran before: a face challenge on the use cases named in
  `face_enrollment` (ADR-0027). Step 4 asks it for credit requests too (F).

Step 3, matrix v2:
- `attack-matrix-v2` keeps v1's `defeated` and adds `defeated_if_bureau_checked`. For credit
  abuse, a bureau-checked face drops out of the defeated factors; nothing else changes. A
  check can only remove defeated factors (validated), and an unknown attack still defeats
  everything.
- **Backtest provenance.** The plan was a new lake version with the provenance. It is
  simpler, and needs no new lake, to derive it in the backtest: onboarding enrolls the face,
  so an account opened (event time minus the bureau's account age) on or after a
  counterfactual go-live (`--face-bureau-since`) has a checked face. Unknown age (bureau down)
  counts as not checked (fail safe).
- `backtest --attack-matrix` defaults to `attack-matrix-v2` (`attack-matrix-v3` since
  ADR-0032). With no `--face-bureau-since`, v2 judges exactly like v1 (the bureau is not live).
- **Finding.** 14 days ending 2026-12-15, seed 42, bureau live since 2026-09-17, candidates
  `rules-v3+policy-v3` and `rules-v3+policy-v4`: v2 gives the same numbers as v1 (stop rate
  47.21% and 76.98%). All 93 credit-abuse events are on accounts the bureau would have
  checked (they are new), against 6 of 1,358 legitimate credit requests. But every credit
  abuse already goes to manual review, so no step-up reaches the matrix. Matrix v2 pays off
  only when a policy asks for face instead of review, which is step 4 (F).

Step 4a, face instead of review on credit (F):
- `policy-v5` = `policy-v4` plus `[face_instead_of_review] use_cases = ["credit_request"]`,
  registered as a draft. Its activation goes through shadow first (ADR-0029).
- **What is swapped.** Only a manual review that the score band asked for. Degraded signals
  (`DEGRADED_SIGNALS`) and a security-floor block keep the review. So does a hard-block reason
  code such as `KYC_REJECTED` when the band was a review already, a case where the floor adds
  no reason code. Reviews added after the policy (new-account Pix limit, no enrolled face) never
  reach the rule.
- **The swap.** The service looks the enrollment up (the same lookup as ADR-0027, memoized, not
  billed). A bureau-checked face turns the result into a HIGH step-up with
  `FACE_INSTEAD_OF_REVIEW`, and the factor is face itself: every other factor is excluded, so
  no face available falls back to the credit fail-safe (manual review). A face never checked
  against the bureau, no enrolled face or no answer keeps the review: it never fails open.
  The challenge decides: passed allows, failed ends in manual review (credit fail-safe).
- **Audit.** `policy_result` still shows what the bands said. A new `face_instead_of_review`
  section (`applied`) appears only under a policy with the rule, next to the `face_enrollment`
  section of the lookup. The shadow path does the same, so policy-v5 can be measured in shadow
  against policy-v4.
- **Finding.** Same lake and window as step 3, bureau live since 2026-09-17,
  `rules-v3+policy-v4` against `rules-v3+policy-v5`. Of the 93 credit-abuse events, 91 go to
  face instead of review. Face resists them (matrix v2), so the stop rate does not move
  (76.98% overall, 100% on credit). The credit review queue drops from 124 to 33 in 14 days
  (−73%). The added cost is R$ 0.84 per 1,000 events overall: the face is paid instead of an
  analyst, whose cost is not modeled. No legitimate review was swapped: the 31 legitimate
  credit reviews are on accounts older than the go-live.
- **Caveat.** The synthetic generator makes every credit abuser a young account and almost
  every legitimate customer an old one (open product-owner item). So the backtest shows the
  best case for fraud and no friction change for legitimate customers. The shadow run on real
  traffic has to confirm both before any activation.

Step 4b, the bureau selfie for a customer without a face (C):
- `policy-v5` adds `[bureau_selfie] use_cases = ["profile_change"]`. Its use cases must be
  checked by `[face_enrollment]` (validated), since only that rule looks the enrollment up.
- **The factor.** `face_bureau_match` (its value is its billable item and SLA service), HIGH
  assurance, SYNTHETIC friction 3 and success rate 0.97. It is kept out of the cost-based
  catalog: it is never chosen by cost nor as a fallback, only offered to a customer without
  a face. Billed per completed verification, like face, at R$ 0.90, to whoever triggered it.
- **The decision.** A profile change whose enrollment lookup says "no face" takes the selfie,
  with `BUREAU_SELFIE_WITHOUT_FACE`, instead of manual review. No face bureau configured, or no
  price for it yet (before it joined), keeps the manual review (`FACE_NOT_ENROLLED`). The audit
  gets a `bureau_selfie` section (`offered`); the shadow path does the same.
- **The challenge.** The selfie passes when it matches the document photo and the bureau holds
  that face under no other identity. A face found under other identities fails (fail safe: a
  face farm); the count is kept in the audit, never the identities. A bureau error spends no
  attempt. Failing it (attempts exhausted or expired) goes to manual review on any use case,
  not to the use case's fail-safe (deny on a profile change), because it replaced a review. A
  failed selfie does not suspend OTP: only a failed enrolled face does (ADR-0027).
- **Enrollment.** A pass enrolls the capture as the customer's face, bureau-checked at that
  instant, through a new `FaceEnroller` port of the biometrics provider (idempotent per
  subject), before the attempt is recorded. Later lookups then see a bureau-checked face, so
  the next profile change asks for plain face, and credit gets face instead of review (F). An
  enrollment failure does not undo the pass: it is recorded (`FACE_ENROLLMENT_FAILED`) and the
  next profile change asks for the selfie again. In the simulator, the enrollment lookup and the
  challenge share one provider store.
- **Not measured by the backtest.** The backtest assumes every customer has a face, so C has no
  effect there; the shadow run measures it.

Step 5, backtest report and activation runbook:
- **Shadow divergence `review_to_face`.** In shadow, v5 turns active manual reviews into face
  challenges. By strictness that is "more permissive", so the ADR-0029 criterion
  `no_more_permissive` would have failed v5 by construction. A review replaced by a HIGH face
  (or bureau selfie) whose shadow reason codes name one of these rules
  (`FACE_INSTEAD_OF_REVIEW`, `BUREAU_SELFIE_WITHOUT_FACE`) is its own kind, `review_to_face`,
  and does not count against the criterion. These are the product-owner rules, and a failed
  challenge still ends in review. Any other laxer divergence is still `more_permissive`. The
  shadow report counts the replaced reviews per day and per rule and lists the first ones to
  sample in `/inspect`.
- **Report** `docs/backtests/2026-12-17-face-bureau.md`:
  - F replaces 91 of 124 credit reviews in 14 days, with the same stop rate.
  - It costs R$ 0.67 per review saved.
  - With matrix v1 (if B is wrong), F lets R$ 1.49 million of credit abuse through in 14 days.
- **Runbook** `docs/runbooks/shadow-policy-v5.md`: shadow, then activation. Besides the five
  report criteria, it adds three gates that no report can check:
  - evidence for B (a pilot or the bureau's fraud data), because the shadow has no fraud labels;
  - the bureau contract and the LGPD basis (DPIA);
  - a sample of the replaced reviews.

## Consequences
+ Credit abuse can be stopped by a factor instead of the review queue, and customers without
  a face get an app path for profile changes.
+ The 1:N count flags face farms without the orchestrator ever learning other identities.
− Face resists credit abuse only for enrollments checked at onboarding. Older customers keep
  the matrix v1 behavior until they enroll again (D-i).
− Each bureau consultation costs R$ 0.90, much more than an OTP. Step 5 measures whether the
  reviews it saves pay for it.
− Biometric data is sensitive personal data. Using a real bureau needs a legal basis and a
  DPIA. This repository uses only the simulator.

## Alternatives
- Full onboarding in the orchestrator (A-ii): more control and cost attribution, but a whole
  new flow. Deferred until the provenance proves its value.
- Batch re-check of existing enrollments (D-ii): faster coverage, at R$ 0.90 per customer and
  with no consent moment. Rejected for now.

## Update (ADR-0033, synthetic-lake-v6)
With legitimate young accounts in the lake, F still replaces almost only fraud reviews (466
in 90 days, 2 legitimate): legitimate young credit requests rarely land in the review band.
F's benefit is analyst time, under decision B (`docs/backtests/2026-12-17-new-accounts.md`).
