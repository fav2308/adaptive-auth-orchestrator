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

Next steps:
3. matrix v2, synthetic lake with provenance, backtest of v1 against v2;
4. `policy-v5` in draft: the bureau selfie for customers without a face, and face instead of
   review on credit requests with a bureau-checked enrollment;
5. backtest report and activation runbook.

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
