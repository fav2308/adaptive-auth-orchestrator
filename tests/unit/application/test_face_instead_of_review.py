"""Face instead of manual review on credit, for a bureau-checked face (ADR-0031, decision F)."""

from datetime import timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from orchestrator.adapters.consumer_registry_memory import SYNTHETIC_CONSUMERS
from orchestrator.adapters.factor_simulators import BiometricsSimulator
from orchestrator.adapters.policy_registry_memory import POLICIES_DIR, load_policy_file
from orchestrator.adapters.price_catalog_memory import synthetic_price_catalog
from orchestrator.adapters.simulators import SimulatorConfig
from orchestrator.application.backtest import SCORERS, Backtester, Candidate, render_markdown
from orchestrator.bootstrap import Runtime
from orchestrator.domain.attack_matrix import ATTACK_MATRIX_V2
from orchestrator.domain.enums import AssuranceLevel, FactorType, Outcome, UseCase
from orchestrator.domain.face_instead_of_review import (
    FACE_INSTEAD_OF_REVIEW,
    NOT_FACE,
    eligible,
    face_instead_of_review,
    swaps,
)
from orchestrator.domain.factor_results import FaceEnrollment
from orchestrator.domain.otp_suspension import FaceInsteadOfReviewRule
from orchestrator.domain.policy import REVIEW, Policy, PolicyResult, ScoreBand
from orchestrator.domain.policy_lifecycle import content_hash
from tests.factories import FIXED_NOW, make_context, make_event
from tests.unit.application.test_backtest import START, _aged, _item, _Source
from tests.unit.application.test_face_provenance import CHECKED_AT
from tests.unit.application.test_provider_calls import POLICY_V4, _runtime

POLICY_V5 = load_policy_file(POLICIES_DIR / "policy-v5.toml")
RULE = FaceInsteadOfReviewRule(use_cases=(UseCase.CREDIT_REQUEST,))
CREDIT = UseCase.CREDIT_REQUEST
#: Emulator, rooted, low trust, new device: a credit request in the manual-review band.
RISKY_DEVICE = "dev-demo-emulator-rooted"


def _result(outcome: Outcome = Outcome.MANUAL_REVIEW, *reasons: str) -> PolicyResult:
    level = AssuranceLevel.HIGH if outcome is Outcome.STEP_UP else AssuranceLevel.NONE
    return PolicyResult(
        outcome=outcome,
        required_assurance=level,
        policy_version="policy-v5",
        reason_codes=reasons,
    )


# -- domain ---------------------------------------------------------------------------------
def test_only_a_score_band_review_on_a_named_use_case_is_eligible() -> None:
    assert eligible(RULE, CREDIT, _result(), ())
    assert not eligible(None, CREDIT, _result(), ())
    assert not eligible(RULE, UseCase.PROFILE_CHANGE, _result(), ())
    assert not eligible(RULE, CREDIT, _result(Outcome.STEP_UP), ())
    assert not eligible(RULE, CREDIT, _result(Outcome.DENY), ())
    # Degraded signals or a security-floor block keep the review.
    assert not eligible(RULE, CREDIT, _result(Outcome.MANUAL_REVIEW, "DEGRADED_SIGNALS"), ())
    assert not eligible(RULE, CREDIT, _result(Outcome.MANUAL_REVIEW, "SECURITY_FLOOR_BLOCK"), ())
    # A band review that the floor would have blocked anyway (it adds no reason code then).
    assert not eligible(RULE, CREDIT, _result(), ("DEVICE_EMULATOR", "KYC_REJECTED"))
    assert eligible(RULE, CREDIT, _result(Outcome.MANUAL_REVIEW, "HIGH_VALUE_TRANSACTION"), ())


def test_only_a_bureau_checked_face_swaps() -> None:
    assert swaps(FaceEnrollment(enrolled=True, bureau_checked_at=CHECKED_AT))
    assert not swaps(FaceEnrollment(enrolled=True))
    assert not swaps(FaceEnrollment(enrolled=False))
    assert not swaps(None)  # no answer keeps the review: never fails open


def test_the_swap_asks_for_face_itself() -> None:
    swapped = face_instead_of_review(_result(Outcome.MANUAL_REVIEW, "DEVICE_NEW"))
    assert swapped.outcome is Outcome.STEP_UP
    assert swapped.required_assurance is AssuranceLevel.HIGH
    assert swapped.reason_codes == ("DEVICE_NEW", FACE_INSTEAD_OF_REVIEW)
    assert FactorType.FACE_BIOMETRICS not in NOT_FACE
    assert NOT_FACE | {FactorType.FACE_BIOMETRICS} == frozenset(FactorType)


def test_the_rule_is_canonical_and_not_empty() -> None:
    rule = FaceInsteadOfReviewRule(use_cases=(CREDIT, UseCase.PIX, CREDIT))
    assert rule.use_cases == (CREDIT, UseCase.PIX)
    with pytest.raises(ValidationError):
        FaceInsteadOfReviewRule(use_cases=())


def test_policy_v5_is_v4_plus_the_rule() -> None:
    assert POLICY_V5.face_instead_of_review == RULE
    assert (
        POLICY_V5.model_copy(
            update={"version": "policy-v4", "face_instead_of_review": None, "bureau_selfie": None}
        )
        == POLICY_V4
    )
    # v4 keeps the hash it was registered with: the new section is left out when unset.
    data = POLICY_V4.model_dump(mode="json")
    assert data["face_instead_of_review"] is None
    assert content_hash(POLICY_V4) != content_hash(POLICY_V5)


# -- decision service -----------------------------------------------------------------------
def _credit(subject: str, device: str = RISKY_DEVICE) -> Any:
    return make_event(
        use_case=CREDIT,
        context=make_context(use_case=CREDIT),
        subject_id=subject,
        device_id=device,
        event_id=uuid4(),
        idempotency_key=str(uuid4()),
    )


async def _decide(runtime: Runtime, event: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    response: dict[str, Any] = (await runtime.decisions.decide(event)).response
    entries = [
        e for e in await runtime.inspection.audit.for_event(event.event_id) if e.type == "decision"
    ]
    return response, entries[-1].payload


async def test_a_bureau_checked_face_replaces_the_review() -> None:
    runtime = _runtime(POLICY_V5)
    decision, payload = await _decide(runtime, _credit("subj-demo-bureau-checked"))
    assert decision["outcome"] == "step_up"
    assert decision["required_assurance"] == "high"
    assert decision["selected_factor"] == "face_biometrics"
    assert decision["challenge_id"] is not None
    assert decision["reason_codes"][-1] == FACE_INSTEAD_OF_REVIEW
    assert payload["policy_result"]["outcome"] == "manual_review"  # what the bands said
    assert payload["face_instead_of_review"] == {"applied": True}
    assert payload["face_enrollment"]["bureau_checked_at"] == "2026-12-17T09:00:00+00:00"
    assert payload["face_enrollment"]["status"] == "ok"


@pytest.mark.parametrize("subject", ["subj-synthetic-0001", "subj-demo-no-face"])
async def test_a_face_not_checked_against_the_bureau_keeps_the_review(subject: str) -> None:
    runtime = _runtime(POLICY_V5)
    decision, payload = await _decide(runtime, _credit(subject))
    assert decision["outcome"] == "manual_review"
    assert decision["challenge_id"] is None
    assert FACE_INSTEAD_OF_REVIEW not in decision["reason_codes"]
    assert payload["face_instead_of_review"] == {"applied": False}
    assert payload["face_enrollment"]["bureau_checked_at"] is None


async def test_no_answer_from_the_enrollment_lookup_keeps_the_review() -> None:
    runtime = _runtime(POLICY_V5)
    runtime.decisions.enricher.face = BiometricsSimulator(config=SimulatorConfig(failure_rate=1.0))
    decision, payload = await _decide(runtime, _credit("subj-demo-bureau-checked"))
    assert decision["outcome"] == "manual_review"
    assert payload["face_instead_of_review"] == {"applied": False}
    assert payload["face_enrollment"]["status"] == "error"


async def test_other_reviews_are_not_looked_up() -> None:
    """A KYC block, a step-up and policy-v4 never ask for the enrollment."""
    runtime = _runtime(POLICY_V5)
    blocked, payload = await _decide(runtime, _credit("subj-demo-kyc-rejected"))
    assert blocked["outcome"] == "manual_review"
    assert "face_instead_of_review" not in payload
    assert payload["face_enrollment"] is None
    stepped, payload = await _decide(
        runtime, _credit("subj-demo-bureau-checked", "dev-demo-trusted")
    )
    assert stepped["outcome"] == "step_up"
    assert "face_instead_of_review" not in payload

    v4 = _runtime(POLICY_V4)
    reviewed, payload = await _decide(v4, _credit("subj-demo-bureau-checked"))
    assert reviewed["outcome"] == "manual_review"
    assert "face_instead_of_review" not in payload


async def _verify(runtime: Runtime, decision: dict[str, Any], answer: str) -> dict[str, Any]:
    result = await runtime.challenges.verify(
        "cards-app",
        UUID(decision["challenge_id"]),
        FactorType.FACE_BIOMETRICS,
        answer,
        str(uuid4()),
    )
    response: dict[str, Any] = result.response
    return response


async def test_the_face_challenge_decides_passed_allows_failed_reviews() -> None:
    runtime = _runtime(POLICY_V5)
    decision, _ = await _decide(runtime, _credit("subj-demo-bureau-checked"))
    passed = await _verify(runtime, decision, "capture-demo-ok")
    assert (passed["status"], passed["final_outcome"]) == ("passed", "allow")

    decision, _ = await _decide(runtime, _credit("subj-demo-bureau-checked"))
    for _ in range(3):
        failed = await _verify(runtime, decision, "capture-demo-spoof")
    assert (failed["status"], failed["final_outcome"]) == ("failed", "manual_review")


async def test_policy_v5_in_shadow_measures_the_swap() -> None:
    runtime = _runtime(POLICY_V4, shadow=POLICY_V5)
    decision, payload = await _decide(runtime, _credit("subj-demo-bureau-checked"))
    assert decision["outcome"] == "manual_review"
    assert "face_instead_of_review" not in payload
    shadow = payload["shadow"]
    assert shadow["policy_version"] == "policy-v5"
    assert (shadow["outcome"], shadow["selected_factor"]) == ("step_up", "face_biometrics")
    assert shadow["divergence"] == ["outcome", "required_assurance", "selected_factor"]
    assert shadow["face_instead_of_review"] == {"applied": True}
    assert shadow["reason_codes"][-1] == FACE_INSTEAD_OF_REVIEW


# -- backtest -------------------------------------------------------------------------------
def _always_review(policy: Policy) -> Policy:
    """``policy`` whose credit requests all land in the manual-review band."""
    credit = policy.use_cases[CREDIT].model_copy(
        update={"bands": (ScoreBand(max_score=100, spec=REVIEW),)}
    )
    return policy.model_copy(update={"use_cases": {**policy.use_cases, CREDIT: credit}})


def test_the_backtest_swaps_reviews_for_a_bureau_checked_face() -> None:
    items = [
        _item(  # credit abuse on an account opened after the bureau: face now resists it
            1,
            fraud=True,
            scenario="credit_abuse",
            use_case=CREDIT,
            value="2000.00",
            signals=_aged(10),
            attack="a1",
        ),
        _item(  # credit abuse on an old account: still a review
            2,
            fraud=True,
            scenario="credit_abuse",
            use_case=CREDIT,
            value="3000.00",
            signals=_aged(900),
            attack="a2",
        ),
        _item(3, use_case=CREDIT, signals=_aged(5)),  # legit, recent account: face, not review
        _item(4, use_case=CREDIT, signals=_aged(None)),  # bureau down: degraded, still a review
    ]
    v4 = Candidate(SCORERS["rules-v3"], _always_review(POLICY_V4))
    v5 = Candidate(SCORERS["rules-v3"], _always_review(POLICY_V5))
    backtester = Backtester(
        _Source(items),
        SYNTHETIC_CONSUMERS,
        synthetic_price_catalog(),
        attack_matrix=ATTACK_MATRIX_V2,
        face_bureau_since=START - timedelta(days=30),
    )
    report = backtester.run([v4, v5], START, START + timedelta(days=1), priced_at=FIXED_NOW)
    before, after = (c.overall for c in report.candidates)
    assert (before.reviews_swapped_for_face, before.fraud_review, before.legit_review) == (0, 2, 2)
    assert after.reviews_swapped_for_face == 2
    assert after.legit_reviews_swapped_for_face == 1
    assert (after.fraud_review, after.legit_review) == (1, 1)
    assert after.fraud_step_up_factors == {"face_biometrics": 1}
    assert after.legit_step_up_factors == {"face_biometrics": 1}
    assert after.fraud_stopped == before.fraud_stopped == 2  # face resists the checked abuse
    assert after.factor_cost_brl > Decimal(0)
    assert "Reviews swapped for face (bureau-checked face)" in render_markdown(report)
