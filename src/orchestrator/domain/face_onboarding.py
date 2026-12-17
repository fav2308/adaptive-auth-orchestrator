"""Face at onboarding: a new account must have a bureau-checked face (ADR-0032).

Product-owner rule: since onboarding started enrolling the face checked against the face bureau
(``since``, 2026-12-17 in the SYNTHETIC setup), every account opened from then on has a
bureau-checked face. An enrollment lookup that says otherwise for such an account is an
inconsistency (an onboarding failure, or fraud):

- no enrolled face: manual review, and no bureau selfie (it would let someone enroll a face on a
  fresh account);
- an enrolled face not checked against the bureau: no face instead of review on credit (F), and
  the decision says why.

The account's opening date is the decision time minus the bureau's account age. An unknown age
(bureau down) or no lookup answer is never an inconsistency: the usual rules apply.
Pure: the lookup lives in the application.
"""

from datetime import datetime, timedelta

from orchestrator.domain.decision import Decision
from orchestrator.domain.enums import AssuranceLevel, Outcome
from orchestrator.domain.factor_results import FaceEnrollment

#: Reason code of a decision on a new account whose face is missing or not bureau-checked.
NEW_ACCOUNT_FACE_INCONSISTENT = "NEW_ACCOUNT_FACE_INCONSISTENT"


def is_new_account(account_age_days: int | None, now: datetime, since: datetime | None) -> bool:
    """Opened on or after ``since``; unknown age, or no ``since`` configured, is not new."""
    if account_age_days is None or since is None:
        return False
    return now - timedelta(days=account_age_days) >= since


def inconsistent(enrollment: FaceEnrollment | None, *, new_account: bool) -> bool:
    """A new account whose answered lookup shows no bureau-checked face."""
    return new_account and enrollment is not None and not enrollment.bureau_checked


def flag(decision: Decision) -> Decision:
    """``decision`` with the reason code (once)."""
    if NEW_ACCOUNT_FACE_INCONSISTENT in decision.reason_codes:
        return decision
    return decision.model_copy(
        update={"reason_codes": (*decision.reason_codes, NEW_ACCOUNT_FACE_INCONSISTENT)}
    )


def review_new_account_without_face(decision: Decision) -> Decision:
    """A new account without a face goes to manual review, never to a bureau selfie."""
    return Decision(
        event_id=decision.event_id,
        outcome=Outcome.MANUAL_REVIEW,
        required_assurance=AssuranceLevel.NONE,
        selected_factor=None,
        policy_version=decision.policy_version,
        reason_codes=(*decision.reason_codes, NEW_ACCOUNT_FACE_INCONSISTENT),
    )
