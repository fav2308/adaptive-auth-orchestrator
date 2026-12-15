"""Consumer policy overrides (FR-11): stricter only, floor still last."""

from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from orchestrator.domain.consumer import Consumer, ConsumerPolicyOverride, next_version
from orchestrator.domain.enums import AssuranceLevel as L
from orchestrator.domain.enums import Outcome, UseCase
from orchestrator.domain.policy import POLICY_V1, evaluate
from orchestrator.domain.risk import RiskAssessment
from orchestrator.domain.signals import Signals
from tests.factories import make_event


def _assess(score: int, reasons: tuple[str, ...] = ()) -> RiskAssessment:
    return RiskAssessment(
        score=score,
        confidence=1.0,
        signals_snapshot=Signals(confidence=1.0),
        scorer_version="rules-v1",
        reason_codes=reasons,
    )


def _eval(
    use_case: UseCase, score: int, override: ConsumerPolicyOverride, **kw: Any
) -> tuple[Outcome, L, tuple[str, ...]]:
    event = make_event(use_case=use_case, **kw)
    r = evaluate(event, _assess(score), POLICY_V1, override=override)
    return r.outcome, r.required_assurance, r.reason_codes


def test_min_assurance_turns_allow_into_step_up() -> None:
    override = ConsumerPolicyOverride(min_assurance=L.SUBSTANTIAL)
    assert _eval(UseCase.LOGIN, 5, override) == (
        Outcome.STEP_UP,
        L.SUBSTANTIAL,
        ("CONSUMER_POLICY_APPLIED",),
    )


def test_deny_from_score_tightens_step_up_into_deny() -> None:
    override = ConsumerPolicyOverride(deny_from_score=50)
    assert _eval(UseCase.LOGIN, 55, override)[0] is Outcome.DENY
    assert _eval(UseCase.LOGIN, 45, override)[0] is Outcome.STEP_UP


def test_override_never_weakens() -> None:
    # Base gives step_up HIGH at 85; an override asking for LOW must not lower it.
    override = ConsumerPolicyOverride(min_assurance=L.LOW)
    outcome, level, reasons = _eval(UseCase.LOGIN, 85, override)
    assert (outcome, level) == (Outcome.STEP_UP, L.HIGH)
    assert "CONSUMER_POLICY_APPLIED" not in reasons


def test_floor_still_applies_after_override() -> None:
    # Pix floor denies from score 90; an override cannot turn that into anything else.
    override = ConsumerPolicyOverride(min_assurance=L.HIGH)
    event = make_event(use_case=UseCase.PIX, value_brl=Decimal("10.00"))
    result = evaluate(event, _assess(95), POLICY_V1, override=override)
    assert result.outcome is Outcome.DENY


def test_override_deny_is_stricter_than_floor_review() -> None:
    # Credit floor blocks rejected KYC with manual_review; a consumer may prefer deny.
    override = ConsumerPolicyOverride(deny_from_score=40)
    event = make_event(use_case=UseCase.CREDIT_REQUEST)
    result = evaluate(event, _assess(40, ("KYC_REJECTED",)), POLICY_V1, override=override)
    assert result.outcome is Outcome.DENY


def test_empty_override_is_rejected() -> None:
    with pytest.raises(ValidationError, match="must set"):
        ConsumerPolicyOverride()


def _consumer(**kw: Any) -> Consumer:
    data: dict[str, Any] = {
        "consumer_id": "cards-app",
        "cost_center": "CC-4120",
        "business_unit": "cards",
        "allowed_use_cases": frozenset({UseCase.LOGIN}),
        "monthly_budget_brl": Decimal("100.00"),
    }
    data.update(kw)
    return Consumer(**data)


def test_override_only_for_allowed_use_cases() -> None:
    with pytest.raises(ValidationError, match="cannot call"):
        _consumer(policy_overrides={UseCase.PIX: ConsumerPolicyOverride(deny_from_score=50)})


def test_override_lookup() -> None:
    override = ConsumerPolicyOverride(deny_from_score=50)
    consumer = _consumer(policy_overrides={UseCase.LOGIN: override})
    assert consumer.override_for(UseCase.LOGIN) == override
    assert _consumer().override_for(UseCase.LOGIN) is None


def test_versions_advance_only_on_change() -> None:
    first = next_version(None, _consumer(version=7, approved_by="a"))
    assert first is not None
    assert first.version == 1
    assert next_version(first, _consumer(approved_by="b")) is None  # same data
    changed = next_version(first, _consumer(active=False, approved_by="b"))
    assert changed is not None
    assert (changed.version, changed.approved_by, changed.active) == (2, "b", False)
