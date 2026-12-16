# ADR-0027: Face on every profile change; a failed face suspends OTP (policy-v4)
**Status:** Accepted · **Date:** 2026-12-16

## Context
The attack matrix (ADR-0025, decision A) says OTP does not resist account takeover: in the
fake-call-center scam the customer reads the code to the attacker. A profile change (new phone,
new e-mail) is how an attacker keeps the account: once the number is theirs, every later OTP
goes to them. Before this, a low-risk profile change was allowed with an OTP (the SUBSTANTIAL
floor), the factor the attacker controls.

Block 2 first planned to exclude OTP for 7 days after a profile change. The product owner
replaced it with a stronger, simpler strategy: confirm the change with face 1:1, and when face
fails, stop trusting OTP for that customer until they prove who they are.

## Decision
Product-owner strategy (rule fine-tuning, block 2, step 3):
- **Face on every profile change.** In `policy-v4` the first `profile_change` band is
  `step_up:high` too, so every profile change asks for face 1:1 (the only HIGH factor). The
  highest band still goes to manual review.
- **No enrolled face → manual review.** `[face_enrollment] manual_review_without_face =
  ["profile_change"]`. When face is chosen on a listed use case, the biometrics provider is
  asked whether the subject has a face enrolled (new port `FaceEnrollmentProvider`, free, same
  short timeout as the SIM check). Not enrolled → `manual_review` with `FACE_NOT_ENROLLED`.
  No answer keeps the face challenge: it still has to be passed, so it never fails open.
- **A definitive face failure suspends OTP.** `[otp_suspension] on_face_failure =
  ["profile_change"]`. When a face challenge on a listed use case ends `failed` (all 3
  attempts rejected), the change is denied (the challenge's fail-safe outcome, as before) and
  OTP is suspended for the subject, with `OTP_SUSPENDED_BY_FACE_FAILURE` on the challenge.
  An expired challenge or a provider outage does not suspend.
- **While suspended, never OTP.** In every use case, when the chosen factor is an OTP and the
  subject is suspended, OTP is ruled out and the factor is chosen again, with the reason code
  `OTP_SUSPENDED_FACE_REQUIRED` so the app can say "to get codes again, validate your face".
  The SIM check is then not called (no OTP left), so it is not billed. A challenge opened
  before the suspension falls back from OTP to the next factor instead of sending a code.
- **A passed face restores OTP**, in any use case (`OTP_RESTORED_BY_FACE`).
- **Or a manual analysis.** A suspension never expires. Besides a passed face, only an analyst
  can lift it, after a manual analysis: `python -m orchestrator.cli otp restore <subject_id>
  --by <analyst>` writes a `restored` event naming the analyst and an `otp_restore` audit entry
  (`OTP_RESTORED_BY_ANALYST`) in one transaction; `otp status <subject_id>` shows the history.
  An analyst can only restore, never suspend (also a database check).
- **Only profile change suspends.** No other use case (not even a high-value Pix) suspends OTP
  on a face failure (product-owner decision).
- **Append-only state.** Each change is a row of `otp_suspension_event` (migration 0013:
  subject, `suspended`/`restored`, the challenge that caused it or the analyst who restored it,
  the event, time; triggers forbid update, delete and truncate). The latest row is the subject's state. It is written by
  the decision journal in the same transaction as the attempt and its audit entry. The
  suspension outlives the policy: rolling back to `policy-v3` stops new suspensions, but
  existing ones are still honored until a face passes.
- **Audit.** The decision entry records `otp_suspended` (when an OTP was considered) and
  `face_enrollment` (lookup status and answer); the challenge entry records `otp_suspension`.
- **Backtest.** Each candidate keeps a per-subject suspension set while replaying in time
  order. The attacker fails face when the matrix says face resists the attack; anyone else
  fails it for good only if all 3 attempts fail (success rate 0.90 each, so 0.1%), decided by a
  stable hash of the event. New metrics: `otp_suspensions` and `legit_otp_suspended_events`.
  The backtest assumes every subject has a face enrolled (the lake has no enrollment data).
- `content_hash` leaves both new sections out when unset, so earlier policies keep their hash.

## Consequences
- 14-day backtest (`docs/backtests/2026-12-16-profile-change-face.md`), `rules-v3`, compared
  with step 2 (`policy-v3` + SIM check only):
  - fraud stopped 53.95% → 54.19%, value not stopped R$ 242,921.64 → R$ 238,424.92: one
    account-takeover Pix of R$ 4,496.72 is moved from OTP to face by a suspension;
  - 11 suspensions, all of attacked subjects (10 SIM swaps, 1 takeover); no legitimate
    customer suspended (expected ~2 in 1,777 face challenges at 0.1%);
  - 1,702 legitimate profile changes move from WhatsApp OTP to face: profile-change mean
    friction 2.09 → 3.03, factor cost +R$ 1,045.81 in 14 days (cost per 1k events +R$ 13.47).
- In this SYNTHETIC lake the SIM check (ADR-0026) already stops the profile changes of SIM
  swaps, so most of the face's protection overlaps with it. The face adds protection the
  carrier cannot give: a takeover without a SIM swap, a SIM change older than 7 days, or a
  carrier outage. The lake's takeovers rarely chain a profile change into payments, so the
  measured gain is a floor, not an estimate of the real one.
- A customer whose face legitimately fails 3 times loses OTP everywhere until they pass face;
  logins and Pix that would use OTP ask for face (friction 3 instead of 2).
- Customers without an enrolled face cannot change their profile in the app: every change is a
  manual review. Onboarding with a face bureau (ADR-0025, matrix v2) is the long-term fix.
- A suspension that the customer cannot clear with face (e.g. a face that no longer matches)
  needs the support team: the manual restore is the only other way out.
