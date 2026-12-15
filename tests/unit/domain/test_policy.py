from decimal import Decimal

import pytest
from pydantic import ValidationError

from orchestrator.domain.enums import AssuranceLevel as L
from orchestrator.domain.enums import Outcome, UseCase
from orchestrator.domain.policy import (
    ALLOW,
    DENY,
    POLICY_V1,
    REVIEW,
    OutcomeSpec,
    Policy,
    ScoreBand,
    SecurityFloor,
    UseCasePolicy,
    evaluate,
    step_up,
    stricter,
)
from orchestrator.domain.risk import RiskAssessment
from orchestrator.domain.signals import Signals
from tests.factories import make_event


def _assess(score: int, confidence: float = 1.0) -> RiskAssessment:
    return RiskAssessment(
        score=score,
        confidence=confidence,
        signals_snapshot=Signals(confidence=confidence),
        scorer_version="rules-v1",
    )


def _eval(
    use_case: UseCase, score: int, confidence: float = 1.0, value: str | None = None
) -> tuple[Outcome, L, tuple[str, ...]]:
    event = make_event(use_case=use_case, value_brl=Decimal(value) if value else None)
    result = evaluate(event, _assess(score, confidence), POLICY_V1)
    assert result.policy_version == "policy-v1"
    return result.outcome, result.required_assurance, result.reason_codes


@pytest.mark.parametrize(
    ("score", "expected"),
    [
        (0, (Outcome.ALLOW, L.NONE)),
        (29, (Outcome.ALLOW, L.NONE)),
        (30, (Outcome.STEP_UP, L.LOW)),
        (60, (Outcome.STEP_UP, L.SUBSTANTIAL)),
        (100, (Outcome.STEP_UP, L.HIGH)),
    ],
)
def test_login_bands(score: int, expected: tuple[Outcome, L]) -> None:
    assert _eval(UseCase.LOGIN, score)[:2] == expected


def test_low_risk_login_is_frictionless() -> None:
    assert _eval(UseCase.LOGIN, 5) == (Outcome.ALLOW, L.NONE, ())


def test_pix_floor_turns_allow_into_low_step_up() -> None:
    assert _eval(UseCase.PIX, 0, value="50.00") == (
        Outcome.STEP_UP,
        L.LOW,
        ("SECURITY_FLOOR_APPLIED",),
    )


def test_pix_high_value_requires_substantial() -> None:
    outcome, level, reasons = _eval(UseCase.PIX, 0, value="1000.00")
    assert (outcome, level) == (Outcome.STEP_UP, L.SUBSTANTIAL)
    assert reasons == ("HIGH_VALUE_TRANSACTION",)


def test_pix_high_score_denied_by_band() -> None:
    assert _eval(UseCase.PIX, 85, value="10.00")[:2] == (Outcome.DENY, L.NONE)


def test_profile_change_floor_is_substantial() -> None:
    assert _eval(UseCase.PROFILE_CHANGE, 0)[:2] == (Outcome.STEP_UP, L.SUBSTANTIAL)


def test_credit_high_score_goes_to_review() -> None:
    assert _eval(UseCase.CREDIT_REQUEST, 90)[:2] == (Outcome.MANUAL_REVIEW, L.NONE)


# Fail-safe matrix (FR-13, docs/architecture/overview.md)
@pytest.mark.parametrize(
    ("use_case", "value", "expected"),
    [
        (UseCase.LOGIN, None, (Outcome.STEP_UP, L.SUBSTANTIAL)),
        (UseCase.PIX, "100.00", (Outcome.STEP_UP, L.SUBSTANTIAL)),
        (UseCase.PIX, "5000.00", (Outcome.DENY, L.NONE)),
        (UseCase.CREDIT_REQUEST, None, (Outcome.MANUAL_REVIEW, L.NONE)),
        (UseCase.PROFILE_CHANGE, None, (Outcome.STEP_UP, L.HIGH)),
    ],
)
def test_fail_safe_matrix_when_degraded(
    use_case: UseCase, value: str | None, expected: tuple[Outcome, L]
) -> None:
    outcome, level, reasons = _eval(use_case, 0, confidence=0.4, value=value)
    assert (outcome, level) == expected
    assert "DEGRADED_SIGNALS" in reasons


def test_degraded_never_weakens_base_outcome() -> None:
    assert _eval(UseCase.LOGIN, 90, confidence=0.0)[:2] == (Outcome.STEP_UP, L.HIGH)


def test_floor_cannot_be_lowered_by_a_permissive_policy() -> None:
    permissive = UseCasePolicy(
        bands=(ScoreBand(max_score=100, spec=ALLOW),), min_confidence=0.0, on_degraded=ALLOW
    )
    policy = Policy(version="lax", use_cases=dict.fromkeys(UseCase, permissive))
    event = make_event(use_case=UseCase.PIX, value_brl=Decimal("10.00"))
    low = evaluate(event, _assess(10), policy)
    assert (low.outcome, low.required_assurance) == (Outcome.STEP_UP, L.LOW)
    high = evaluate(event, _assess(95), policy)
    assert high.outcome is Outcome.DENY
    assert "SECURITY_FLOOR_DENY" in high.reason_codes


def test_floor_deny_reason_not_duplicated_when_already_denied() -> None:
    assert _eval(UseCase.PIX, 95, value="10.00")[2] == ()


def test_floor_does_not_weaken_review() -> None:
    floors = {uc: SecurityFloor(min_assurance=L.HIGH) for uc in UseCase}
    event = make_event(use_case=UseCase.CREDIT_REQUEST)
    result = evaluate(event, _assess(90), POLICY_V1, floors)
    assert result.outcome is Outcome.MANUAL_REVIEW


def test_outcome_spec_validation() -> None:
    with pytest.raises(ValidationError):
        OutcomeSpec(outcome=Outcome.STEP_UP)
    with pytest.raises(ValidationError):
        OutcomeSpec(outcome=Outcome.ALLOW, required_assurance=L.LOW)


def test_stricter_ordering() -> None:
    assert stricter(ALLOW, step_up(L.LOW)) == step_up(L.LOW)
    assert stricter(step_up(L.HIGH), REVIEW) == REVIEW
    assert stricter(DENY, REVIEW) == DENY
    assert stricter(step_up(L.HIGH), step_up(L.LOW)) == step_up(L.HIGH)


@pytest.mark.parametrize(
    "limits", [(50,), (60, 40, 100), (50, 50, 100)], ids=["no-100", "unsorted", "dup"]
)
def test_bands_must_cover_scale(limits: tuple[int, ...]) -> None:
    with pytest.raises(ValidationError):
        UseCasePolicy(
            bands=tuple(ScoreBand(max_score=m, spec=ALLOW) for m in limits),
            min_confidence=0.5,
            on_degraded=ALLOW,
        )


def test_policy_must_cover_all_use_cases() -> None:
    with pytest.raises(ValidationError, match="missing use cases"):
        Policy(version="x", use_cases={UseCase.LOGIN: POLICY_V1.use_cases[UseCase.LOGIN]})


def _assess_with(score: int, reasons: tuple[str, ...], confidence: float = 1.0) -> RiskAssessment:
    return RiskAssessment(
        score=score,
        confidence=confidence,
        reason_codes=reasons,
        signals_snapshot=Signals(confidence=confidence),
        scorer_version="rules-v1",
    )


@pytest.mark.parametrize(
    ("use_case", "value", "expected"),
    [
        (UseCase.LOGIN, None, Outcome.DENY),
        (UseCase.PIX, "10.00", Outcome.DENY),
        (UseCase.CREDIT_REQUEST, None, Outcome.MANUAL_REVIEW),
        (UseCase.PROFILE_CHANGE, None, Outcome.DENY),
    ],
)
def test_rejected_kyc_is_blocked_whatever_the_score(
    use_case: UseCase, value: str | None, expected: Outcome
) -> None:
    event = make_event(use_case=use_case, value_brl=Decimal(value) if value else None)
    result = evaluate(event, _assess_with(40, ("KYC_REJECTED",)), POLICY_V1)
    assert result.outcome is expected
    assert result.required_assurance is L.NONE
    assert "SECURITY_FLOOR_BLOCK" in result.reason_codes


def test_block_does_not_weaken_a_deny() -> None:
    event = make_event(use_case=UseCase.CREDIT_REQUEST)
    floors = {
        uc: SecurityFloor(
            min_assurance=L.NONE,
            deny_from_score=50,
            block_on_reasons=frozenset({"KYC_REJECTED"}),
            block_outcome=Outcome.MANUAL_REVIEW,
        )
        for uc in UseCase
    }
    result = evaluate(event, _assess_with(60, ("KYC_REJECTED",)), POLICY_V1, floors)
    assert result.outcome is Outcome.DENY


def test_block_outcome_must_block() -> None:
    with pytest.raises(ValidationError, match="block_outcome"):
        SecurityFloor(min_assurance=L.NONE, block_outcome=Outcome.STEP_UP)


def test_any_single_provider_outage_counts_as_degraded() -> None:
    # Bureau down leaves confidence at 0.6 (device weight), below the 0.7 minimum.
    outcome, level, reasons = _eval(UseCase.LOGIN, 10, confidence=0.6)
    assert (outcome, level) == (Outcome.STEP_UP, L.SUBSTANTIAL)
    assert "DEGRADED_SIGNALS" in reasons
