"""Bureau selfie for a profile change without an enrolled face (ADR-0031, decision C)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from orchestrator.adapters.factor_simulators import BiometricsSimulator, FaceBureauSimulator
from orchestrator.bootstrap import Runtime, challenge_lock_ttl, resolve_timeouts
from orchestrator.config import Settings
from orchestrator.domain.challenge import (
    AttemptKind,
    AttemptResult,
    Challenge,
    ChallengeState,
    ChallengeStatus,
    FactorAttempt,
    final_outcome,
)
from orchestrator.domain.decision import Decision
from orchestrator.domain.enums import (
    AssuranceLevel,
    CostCategory,
    FactorType,
    Outcome,
    UseCase,
)
from orchestrator.domain.factor_results import FaceBureauMatch, FaceEnrollment
from orchestrator.domain.factors import FACE_BUREAU_SPEC, FACTOR_CATALOG_V1, priced_choice
from orchestrator.domain.otp_suspension import (
    BUREAU_SELFIE_WITHOUT_FACE,
    FACE_ENROLLED_BY_BUREAU,
    FACE_ENROLLMENT_FAILED,
    FACE_NOT_ENROLLED,
    BureauSelfieRule,
    bureau_selfie_passes,
    bureau_selfie_without_face,
)
from orchestrator.domain.policy import Policy
from orchestrator.ports.providers import ProviderError
from tests.factories import FIXED_NOW, make_context
from tests.unit.application.test_face_instead_of_review import POLICY_V5
from tests.unit.application.test_provider_calls import POLICY_V4, _lake, _profile_change, _runtime

#: After the face bureau joined (2026-12-17): its price applies.
AFTER = datetime(2026, 12, 18, 10, 0, tzinfo=UTC)
NO_FACE = "subj-demo-no-face"
OK, MISMATCH, DUPLICATE = (
    "capture-demo-bureau-ok",
    "capture-demo-bureau-mismatch",
    "capture-demo-bureau-duplicate",
)


def _match(matched: bool = True, others: int = 0) -> FaceBureauMatch:
    return FaceBureauMatch(matched=matched, other_identities=others, provider_reference="fbu-1")


# -- domain ---------------------------------------------------------------------------------
def test_a_selfie_passes_only_matched_and_under_no_other_identity() -> None:
    assert bureau_selfie_passes(_match())
    assert not bureau_selfie_passes(_match(matched=False))
    assert not bureau_selfie_passes(_match(others=2))  # a face farm fails, fail safe


def test_the_decision_asks_for_the_bureau_selfie() -> None:
    base = Decision(
        event_id=uuid4(),
        outcome=Outcome.STEP_UP,
        required_assurance=AssuranceLevel.HIGH,
        selected_factor=FactorType.FACE_BIOMETRICS,
        policy_version="policy-v5",
        reason_codes=("DEVICE_NEW",),
    )
    selfie = bureau_selfie_without_face(base)
    assert selfie.selected_factor is FactorType.FACE_BUREAU
    assert (selfie.outcome, selfie.required_assurance) == (Outcome.STEP_UP, AssuranceLevel.HIGH)
    assert selfie.reason_codes == ("DEVICE_NEW", BUREAU_SELFIE_WITHOUT_FACE)


def test_the_rule_needs_the_face_enrollment_check() -> None:
    assert BureauSelfieRule(use_cases=(UseCase.PROFILE_CHANGE,) * 2).use_cases == (
        UseCase.PROFILE_CHANGE,
    )
    with pytest.raises(ValidationError):
        BureauSelfieRule(use_cases=())
    data = POLICY_V5.model_dump()
    data["bureau_selfie"] = {"use_cases": ("credit_request",)}
    with pytest.raises(ValidationError, match="checked by face_enrollment"):
        Policy.model_validate(data)
    data["bureau_selfie"], data["face_enrollment"] = {"use_cases": ("profile_change",)}, None
    with pytest.raises(ValidationError, match="checked by face_enrollment"):
        Policy.model_validate(data)


def test_the_selfie_is_out_of_the_catalog_and_billed_per_verification() -> None:
    assert FactorType.FACE_BUREAU not in {s.factor for s in FACTOR_CATALOG_V1}
    choice = priced_choice(FACE_BUREAU_SPEC, Decimal("0.9000"))
    assert choice.expected_cost_brl == Decimal("0.9278")  # 0.90 / 0.97
    attempt = FactorAttempt(
        challenge_id=uuid4(),
        seq=1,
        kind=AttemptKind.VERIFY,
        factor=FactorType.FACE_BUREAU,
        result=AttemptResult.REJECTED,
        occurred_at=FIXED_NOW,
        provider="face-bureau-sim",
        provider_status="ok",
        latency_ms=1,
    )
    assert attempt.billable


@pytest.mark.parametrize(
    ("factor", "expected"),
    [(FactorType.FACE_BUREAU, Outcome.MANUAL_REVIEW), (FactorType.FACE_BIOMETRICS, Outcome.DENY)],
)
def test_a_failed_selfie_goes_to_review_a_failed_face_is_denied(
    factor: FactorType, expected: Outcome
) -> None:
    challenge = Challenge(
        challenge_id=uuid4(),
        event_id=uuid4(),
        context=make_context(use_case=UseCase.PROFILE_CHANGE),
        subject_id="s",
        required_assurance=AssuranceLevel.HIGH,
        initial_factor=factor,
        created_at=FIXED_NOW,
        expires_at=FIXED_NOW + timedelta(minutes=5),
    )
    state = ChallengeState(
        status=ChallengeStatus.FAILED,
        active_factor=factor,
        dispatched=False,
        rejected_attempts=3,
        remaining_attempts=0,
        unavailable_factors=frozenset(),
        next_seq=4,
    )
    assert final_outcome(challenge, state) is expected


async def test_the_simulator_enrolls_once_and_the_lookup_sees_it() -> None:
    sim = BiometricsSimulator(not_enrolled=frozenset({"s"}), failing_keys=frozenset({"down"}))
    assert await sim.enrollment("s") == FaceEnrollment(enrolled=False)
    assert await sim.enroll("s", "cap", bureau_checked_at=AFTER) == FaceEnrollment(
        enrolled=True, bureau_checked_at=AFTER
    )
    later = AFTER + timedelta(days=1)
    assert (await sim.enroll("s", "cap2", bureau_checked_at=later)).bureau_checked_at == AFTER
    assert await sim.enrollment("s") == FaceEnrollment(enrolled=True, bureau_checked_at=AFTER)
    with pytest.raises(ProviderError):
        await sim.enroll("down", "cap", bureau_checked_at=AFTER)


def test_the_challenge_lock_outlives_a_selfie_and_its_enrollment() -> None:
    timeouts = resolve_timeouts(Settings())
    lock = challenge_lock_ttl(timeouts)
    assert lock >= timedelta(milliseconds=timeouts.face_bureau_ms + timeouts.factor_ms)


# -- decision and challenge (in-memory runtime) ---------------------------------------------
def _at(runtime: Runtime, now: datetime = AFTER) -> Runtime:
    runtime.decisions.clock = lambda: now
    runtime.challenges.clock = lambda: now
    return runtime


async def _decide(runtime: Runtime, event: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    response: dict[str, Any] = (await runtime.decisions.decide(event)).response
    entries = [
        e for e in await runtime.inspection.audit.for_event(event.event_id) if e.type == "decision"
    ]
    return response, entries[-1].payload


async def _verify(runtime: Runtime, decision: dict[str, Any], capture: str) -> dict[str, Any]:
    result = await runtime.challenges.verify(
        "registry-app",
        UUID(decision["challenge_id"]),
        FactorType.FACE_BUREAU,
        capture,
        str(uuid4()),
    )
    response: dict[str, Any] = result.response
    return response


async def _verify_payload(runtime: Runtime, decision: dict[str, Any]) -> dict[str, Any]:
    entries = [
        e
        for e in await runtime.inspection.audit.for_event(UUID(decision["event_id"]))
        if e.type == "challenge_verify"
    ]
    payload: dict[str, Any] = entries[-1].payload
    return payload


async def test_no_face_takes_a_bureau_selfie_that_enrolls_the_face(tmp_path: Path) -> None:
    runtime = _at(_runtime(POLICY_V5))
    event = _profile_change(NO_FACE)
    decision, payload = await _decide(runtime, event)
    assert decision["outcome"] == "step_up"
    assert decision["selected_factor"] == "face_bureau_match"
    assert decision["required_assurance"] == "high"
    assert decision["reason_codes"][-1] == BUREAU_SELFIE_WITHOUT_FACE
    assert FACE_NOT_ENROLLED not in decision["reason_codes"]
    assert payload["bureau_selfie"] == {"offered": True}
    assert payload["face_enrollment"]["enrolled"] is False
    assert payload["factor_choice"]["expected_cost_brl"] == "0.9278"

    passed = await _verify(runtime, decision, OK)
    assert (passed["status"], passed["final_outcome"]) == ("passed", "allow")
    assert passed["reason_codes"][-1] == FACE_ENROLLED_BY_BUREAU
    assert passed["attempt_cost_brl"] == "0.9000"
    verify = await _verify_payload(runtime, decision)
    assert verify["face_enrollment"] == FACE_ENROLLED_BY_BUREAU
    assert verify["other_identities"] == 0
    assert OK not in str(verify)  # the capture reference is never stored
    costs = await runtime.inspection.costs.for_event(event.event_id)
    [cost] = [c for c in costs if c.category is CostCategory.FACTOR]
    assert (cost.item, cost.provider, cost.unit_cost_brl) == (
        "face_bureau_match",
        "face-bureau-sim",
        Decimal("0.9000"),
    )
    assert cost.context.cost_center == "CC-2210"  # billed to whoever triggered it

    # The face is now enrolled and bureau-checked: the next change asks for a plain face.
    again, payload = await _decide(runtime, _profile_change(NO_FACE))
    assert again["selected_factor"] == "face_biometrics"
    assert payload["face_enrollment"]["bureau_checked_at"] == AFTER.isoformat()
    assert "bureau_selfie" not in payload

    lake = await _lake(runtime, tmp_path)
    rows = lake.execute(
        "SELECT operation, provider, service, status FROM provider_calls WHERE source = 'challenge'"
    ).fetchall()
    assert rows == [("verify", "face-bureau-sim", "face_bureau_match", "ok")]


@pytest.mark.parametrize("capture", [MISMATCH, DUPLICATE])
async def test_a_failed_selfie_goes_to_manual_review_and_enrolls_nothing(capture: str) -> None:
    runtime = _at(_runtime(POLICY_V5))
    decision, _ = await _decide(runtime, _profile_change(NO_FACE))
    for _ in range(3):
        failed = await _verify(runtime, decision, capture)
    assert (failed["status"], failed["final_outcome"]) == ("failed", "manual_review")
    verify = await _verify_payload(runtime, decision)
    assert verify["other_identities"] == (3 if capture == DUPLICATE else 0)
    assert "face_enrollment" not in verify
    assert verify["otp_suspension"] is None  # only a failed plain face suspends OTP
    again, _ = await _decide(runtime, _profile_change(NO_FACE))
    assert again["selected_factor"] == "face_bureau_match"  # still no face


async def test_bureau_down_spends_no_attempt() -> None:
    runtime = _at(_runtime(POLICY_V5))
    runtime.challenges.face_bureau = FaceBureauSimulator(failing_keys=frozenset({OK}))
    decision, _ = await _decide(runtime, _profile_change(NO_FACE))
    pending = await _verify(runtime, decision, OK)
    assert pending["status"] == "pending"
    assert pending["last_attempt"]["result"] == "provider_error"
    assert pending["remaining_attempts"] == 3
    assert pending["attempt_cost_brl"] == "0.0000"

    runtime.challenges.face_bureau = None  # not configured: the same, never a pass
    pending = await _verify(runtime, decision, OK)
    assert pending["last_attempt"]["result"] == "provider_error"


async def test_a_pass_whose_enrollment_fails_still_passes() -> None:
    runtime = _at(_runtime(POLICY_V5))
    runtime.challenges.face_enroller = BiometricsSimulator(failing_keys=frozenset({NO_FACE}))
    decision, _ = await _decide(runtime, _profile_change(NO_FACE))
    passed = await _verify(runtime, decision, OK)
    assert (passed["status"], passed["final_outcome"]) == ("passed", "allow")
    assert passed["reason_codes"][-1] == FACE_ENROLLMENT_FAILED
    again, _ = await _decide(runtime, _profile_change(NO_FACE))
    assert again["selected_factor"] == "face_bureau_match"  # asked again next time

    runtime.challenges.face_enroller = None
    decision, _ = await _decide(runtime, _profile_change(NO_FACE))
    assert (await _verify(runtime, decision, OK))["reason_codes"][-1] == FACE_ENROLLMENT_FAILED


async def test_without_a_price_or_a_bureau_the_review_stays() -> None:
    before = _at(_runtime(POLICY_V5), FIXED_NOW)  # before the bureau joined: no price
    decision, payload = await _decide(before, _profile_change(NO_FACE))
    assert decision["outcome"] == "manual_review"
    assert decision["reason_codes"][-1] == FACE_NOT_ENROLLED
    assert payload["bureau_selfie"] == {"offered": False}

    runtime = _at(_runtime(POLICY_V5))
    runtime.decisions.bureau_selfie = None
    decision, _ = await _decide(runtime, _profile_change(NO_FACE))
    assert decision["outcome"] == "manual_review"

    v4 = _at(_runtime(POLICY_V4))
    decision, payload = await _decide(v4, _profile_change(NO_FACE))
    assert decision["outcome"] == "manual_review"
    assert "bureau_selfie" not in payload


async def test_policy_v5_in_shadow_measures_the_selfie() -> None:
    runtime = _at(_runtime(POLICY_V4, shadow=POLICY_V5))
    decision, payload = await _decide(runtime, _profile_change(NO_FACE))
    assert decision["outcome"] == "manual_review"
    shadow = payload["shadow"]
    assert (shadow["outcome"], shadow["selected_factor"]) == ("step_up", "face_bureau_match")
    assert shadow["bureau_selfie"] == {"offered": True}
    assert shadow["estimated_factor_cost_brl"] == "0.9278"
