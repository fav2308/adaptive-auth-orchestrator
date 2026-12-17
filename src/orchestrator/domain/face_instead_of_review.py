"""Face instead of manual review on credit (matrix v2 with bureau, step 4, decision F; ADR-0031).

Product-owner decision: a credit request whose score lands in the manual-review band is
confirmed with a face 1:1 challenge instead, but only when the customer's face was checked
against the bureau (its enrollment is bureau-checked). The face then resists credit abuse
(attack matrix v2). The challenge's end decides: passed allows, failed falls back to the
use case's fail-safe outcome (manual review on credit).

Only a review that the score band asked for is swapped. A review kept for any other reason
stays a review:

- degraded signals (``DEGRADED_SIGNALS``): the score is not trusted;
- a security-floor block (a hard-block reason code such as ``KYC_REJECTED``), even when the
  band was a review already and the floor added no reason code;
- reviews added after the policy (new-account Pix limit, no enrolled face): not reviews of
  this result, so they never reach this rule.

Pure: the enrollment lookup lives in the application.
"""

from collections.abc import Mapping

from orchestrator.domain.enums import AssuranceLevel, FactorType, Outcome, UseCase
from orchestrator.domain.factor_results import FaceEnrollment
from orchestrator.domain.otp_suspension import FaceInsteadOfReviewRule
from orchestrator.domain.policy import SECURITY_FLOORS, PolicyResult, SecurityFloor

#: Reason code of a decision that asks for face where the policy asked for manual review.
FACE_INSTEAD_OF_REVIEW = "FACE_INSTEAD_OF_REVIEW"
#: Every factor but face: the swap asks for face itself, not any HIGH factor.
NOT_FACE: frozenset[FactorType] = frozenset(FactorType) - {FactorType.FACE_BIOMETRICS}

_KEPT_REVIEW = frozenset({"DEGRADED_SIGNALS", "SECURITY_FLOOR_BLOCK"})


def eligible(
    rule: FaceInsteadOfReviewRule | None,
    use_case: UseCase,
    result: PolicyResult,
    assessment_reasons: tuple[str, ...],
    floors: Mapping[UseCase, SecurityFloor] = SECURITY_FLOORS,
) -> bool:
    """Whether ``result`` is a score-band review that the rule may swap for face."""
    return (
        rule is not None
        and use_case in rule.use_cases
        and result.outcome is Outcome.MANUAL_REVIEW
        and not _KEPT_REVIEW.intersection(result.reason_codes)
        and not floors[use_case].block_on_reasons.intersection(assessment_reasons)
    )


def swaps(enrollment: FaceEnrollment | None) -> bool:
    """A bureau-checked face only; no answer keeps the review (never fails open)."""
    return enrollment is not None and enrollment.bureau_checked


def face_instead_of_review(result: PolicyResult) -> PolicyResult:
    """The result once the review is swapped: a HIGH step-up, with the reason code."""
    return result.model_copy(
        update={
            "outcome": Outcome.STEP_UP,
            "required_assurance": AssuranceLevel.HIGH,
            "reason_codes": (*result.reason_codes, FACE_INSTEAD_OF_REVIEW),
        }
    )
