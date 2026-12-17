"""Face on profile change and OTP suspension (ADR-0027): rules, decision, challenge, store."""

from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from orchestrator.adapters.challenge_store_memory import InMemoryChallengeStore
from orchestrator.adapters.factor_simulators import BiometricsSimulator
from orchestrator.adapters.policy_registry_memory import (
    POLICIES_DIR,
    InMemoryPolicyRegistry,
    load_policy_file,
)
from orchestrator.adapters.simulators import SimulatorConfig
from orchestrator.application.otp_suspension import (
    OTP_RESTORE_AUDIT_TYPE,
    NotSuspendedError,
    OtpSuspensionService,
)
from orchestrator.bootstrap import Runtime, build_runtime
from orchestrator.cli_otp import format_history
from orchestrator.config import Settings
from orchestrator.domain.audit import DuplicateEntryError
from orchestrator.domain.decision import Decision
from orchestrator.domain.enums import AssuranceLevel, FactorType, Outcome, UseCase
from orchestrator.domain.otp_suspension import (
    FACE_NOT_ENROLLED,
    OTP_SUSPENDED,
    FaceEnrollmentRule,
    OtpSuspensionEvent,
    OtpSuspensionRule,
    SuspensionKind,
    is_suspended,
    manual_review_without_face,
    suspension_change,
)
from orchestrator.domain.policy_lifecycle import PolicySet
from orchestrator.ports.providers import ProviderError
from tests.factories import FIXED_NOW, make_context, make_event

POLICY_V3 = load_policy_file(POLICIES_DIR / "policy-v3.toml")
POLICY_V4 = load_policy_file(POLICIES_DIR / "policy-v4.toml")
SUBJECT = "subj-synthetic-0001"
RULE = OtpSuspensionRule(on_face_failure=(UseCase.PROFILE_CHANGE,))


def _suspension(kind: SuspensionKind, minutes: int, subject: str = SUBJECT) -> OtpSuspensionEvent:
    return OtpSuspensionEvent(
        suspension_event_id=uuid4(),
        subject_id=subject,
        kind=kind,
        challenge_id=uuid4(),
        event_id=uuid4(),
        occurred_at=FIXED_NOW + timedelta(minutes=minutes),
    )


# -- domain ---------------------------------------------------------------------------------
def test_the_latest_event_is_the_state() -> None:
    suspended = _suspension(SuspensionKind.SUSPENDED, 1)
    restored = _suspension(SuspensionKind.RESTORED, 2)
    assert not is_suspended([])
    assert is_suspended([suspended])
    assert not is_suspended([restored, suspended])  # order of the input does not matter
    assert is_suspended([restored, suspended, _suspension(SuspensionKind.SUSPENDED, 3)])


@pytest.mark.parametrize(
    ("use_case", "failed", "passed", "suspended", "rule", "expected"),
    [
        (UseCase.PROFILE_CHANGE, True, False, False, RULE, SuspensionKind.SUSPENDED),
        (UseCase.PROFILE_CHANGE, True, False, True, RULE, None),  # already suspended
        (UseCase.LOGIN, True, False, False, RULE, None),  # not a use case that suspends
        (UseCase.PROFILE_CHANGE, True, False, False, None, None),  # policy without the rule
        (UseCase.LOGIN, False, True, True, RULE, SuspensionKind.RESTORED),  # any use case
        (UseCase.LOGIN, False, True, True, None, SuspensionKind.RESTORED),
        (UseCase.LOGIN, False, True, False, RULE, None),  # nothing to restore
        (UseCase.PROFILE_CHANGE, False, False, False, RULE, None),  # expired, not failed
    ],
)
def test_suspension_change(
    use_case: UseCase,
    failed: bool,
    passed: bool,
    suspended: bool,
    rule: OtpSuspensionRule | None,
    expected: SuspensionKind | None,
) -> None:
    change = suspension_change(
        use_case=use_case,
        face_failed=failed,
        face_passed=passed,
        suspended=suspended,
        rule=rule,
    )
    assert change is expected


def test_rules_are_canonical_so_the_policy_hash_is_stable() -> None:
    rule = OtpSuspensionRule.model_validate({"on_face_failure": ["pix", "login", "pix"]})
    assert rule.on_face_failure == (UseCase.LOGIN, UseCase.PIX)
    enrollment = FaceEnrollmentRule.model_validate(
        {"manual_review_without_face": ["profile_change", "credit_request"]}
    )
    assert enrollment.manual_review_without_face == (
        UseCase.CREDIT_REQUEST,
        UseCase.PROFILE_CHANGE,
    )
    with pytest.raises(ValidationError):
        OtpSuspensionRule.model_validate({"on_face_failure": ["onboarding"]})


def test_manual_review_without_face() -> None:
    decision = Decision(
        event_id=uuid4(),
        outcome=Outcome.STEP_UP,
        required_assurance=AssuranceLevel.HIGH,
        selected_factor=FactorType.FACE_BIOMETRICS,
        policy_version="policy-v4",
        reason_codes=("DEVICE_KNOWN",),
    )
    review = manual_review_without_face(decision)
    assert review.outcome is Outcome.MANUAL_REVIEW
    assert review.selected_factor is None
    assert review.required_assurance is AssuranceLevel.NONE
    assert review.reason_codes == ("DEVICE_KNOWN", FACE_NOT_ENROLLED)


def test_policy_v4_asks_for_face_on_every_profile_change() -> None:
    bands = POLICY_V4.use_cases[UseCase.PROFILE_CHANGE].bands
    assert [b.spec.outcome for b in bands[:2]] == [Outcome.STEP_UP, Outcome.STEP_UP]
    assert {b.spec.required_assurance for b in bands[:2]} == {AssuranceLevel.HIGH}
    assert POLICY_V4.otp_suspension == RULE
    assert POLICY_V4.face_enrollment == FaceEnrollmentRule(
        manual_review_without_face=(UseCase.PROFILE_CHANGE,)
    )
    assert POLICY_V3.otp_suspension is None
    assert POLICY_V3.face_enrollment is None


# -- store ----------------------------------------------------------------------------------
async def test_memory_store_appends_and_rejects_a_duplicate_id() -> None:
    store = InMemoryChallengeStore()
    event = _suspension(SuspensionKind.SUSPENDED, 1)
    store.check_writable(None, (), event)
    store.write(None, (), event)
    assert await store.otp_suspensions(SUBJECT) == (event,)
    assert await store.otp_suspensions("someone-else") == ()
    with pytest.raises(DuplicateEntryError):
        store.check_writable(None, (), event)


# -- decision and challenge (in-memory runtime) ---------------------------------------------
def _runtime(policy: Any = POLICY_V4) -> Runtime:
    settings = Settings(sim_device_latency_ms=0, sim_bureau_latency_ms=0, sim_simswap_latency_ms=0)
    return build_runtime(settings, policies=InMemoryPolicyRegistry(PolicySet(active=policy)))


def _profile_change(subject: str = SUBJECT) -> Any:
    context = make_context(
        consumer_id="registry-app",
        cost_center="CC-2210",
        business_unit="registry",
        use_case=UseCase.PROFILE_CHANGE,
    )
    return make_event(
        use_case=UseCase.PROFILE_CHANGE,
        context=context,
        subject_id=subject,
        event_id=uuid4(),
        idempotency_key=str(uuid4()),
    )


def _login(subject: str = SUBJECT) -> Any:
    """Emulator device: score 60, a SUBSTANTIAL step-up whose cheapest factor is an OTP."""
    return make_event(
        subject_id=subject,
        device_id="dev-demo-emulator",
        event_id=uuid4(),
        idempotency_key=str(uuid4()),
    )


async def _decide(runtime: Runtime, event: Any) -> dict[str, Any]:
    response: dict[str, Any] = (await runtime.decisions.decide(event)).response
    return response


async def _verify(
    runtime: Runtime, decision: dict[str, Any], consumer: str, answer: str
) -> dict[str, Any]:
    result = await runtime.challenges.verify(
        consumer,
        UUID(decision["challenge_id"]),
        FactorType.FACE_BIOMETRICS,
        answer,
        str(uuid4()),
    )
    response: dict[str, Any] = result.response
    return response


async def _payload(runtime: Runtime, event_id: UUID, audit_type: str) -> dict[str, Any]:
    entries = [
        e for e in await runtime.inspection.audit.for_event(event_id) if e.type == audit_type
    ]
    payload: dict[str, Any] = entries[-1].payload
    return payload


async def _fail_face_on_profile_change(runtime: Runtime) -> dict[str, Any]:
    decision = await _decide(runtime, _profile_change())
    assert decision["outcome"] == "step_up"
    assert decision["selected_factor"] == "face_biometrics"
    assert decision["required_assurance"] == "high"
    for _ in range(2):
        pending = await _verify(runtime, decision, "registry-app", "capture-demo-spoof")
        assert pending["status"] == "pending"
    return await _verify(runtime, decision, "registry-app", "capture-demo-spoof")


async def test_a_failed_face_on_profile_change_suspends_otp_until_a_face_passes() -> None:
    runtime = _runtime()
    assert (await _decide(runtime, _login()))["selected_factor"] == "otp_whatsapp"

    failed = await _fail_face_on_profile_change(runtime)
    assert failed["status"] == "failed"
    assert failed["final_outcome"] == "deny"
    assert failed["reason_codes"][-1] == "OTP_SUSPENDED_BY_FACE_FAILURE"
    (suspension,) = await runtime.inspection.challenges.otp_suspensions(SUBJECT)
    assert suspension.kind is SuspensionKind.SUSPENDED
    assert str(suspension.challenge_id) == failed["challenge_id"]
    verify = await _payload(runtime, UUID(failed["event_id"]), "challenge_verify")
    assert verify["otp_suspension"] == "suspended"

    # While suspended, no use case gets an OTP: the login asks for face and says why.
    login = _login()
    suspended = await _decide(runtime, login)
    assert suspended["outcome"] == "step_up"
    assert suspended["selected_factor"] == "face_biometrics"
    assert suspended["reason_codes"][-1] == OTP_SUSPENDED
    payload = await _payload(runtime, login.event_id, "decision")
    assert payload["otp_suspended"] is True
    assert payload["sim_check"] is None  # no OTP left: the carrier is not asked (nor billed)

    # A passed face restores OTP.
    passed = await _verify(runtime, suspended, "cards-app", "capture-demo-ok")
    assert passed["status"] == "passed"
    assert passed["reason_codes"][-1] == "OTP_RESTORED_BY_FACE"
    kinds = [e.kind for e in await runtime.inspection.challenges.otp_suspensions(SUBJECT)]
    assert kinds == [SuspensionKind.SUSPENDED, SuspensionKind.RESTORED]
    assert (await _decide(runtime, _login()))["selected_factor"] == "otp_whatsapp"


async def test_a_passed_face_on_a_subject_not_suspended_records_nothing() -> None:
    runtime = _runtime()
    decision = await _decide(runtime, _profile_change())
    passed = await _verify(runtime, decision, "registry-app", "capture-demo-ok")
    assert passed["final_outcome"] == "allow"
    assert "OTP_RESTORED_BY_FACE" not in passed["reason_codes"]
    assert await runtime.inspection.challenges.otp_suspensions(SUBJECT) == ()


async def test_a_pending_otp_challenge_is_not_sent_after_a_suspension() -> None:
    """Suspended after the decision: the dispatch falls back to face instead of sending."""
    runtime = _runtime()
    before = await _decide(runtime, _login())
    assert before["selected_factor"] == "otp_whatsapp"
    await _fail_face_on_profile_change(runtime)

    result = await runtime.challenges.dispatch(
        "cards-app", UUID(before["challenge_id"]), str(uuid4())
    )
    assert result.response["active_factor"] == "face_biometrics"
    assert result.response["dispatched"] is False
    assert result.response["last_attempt"] == {
        "kind": "fallback",
        "factor": "face_biometrics",
        "result": "switched",
    }
    payload = await _payload(runtime, UUID(before["event_id"]), "challenge_dispatch")
    assert payload["otp_suspended"] is True
    assert payload["cost_event_ids"] == []  # no code was sent, nothing billed


async def test_policy_v3_does_not_suspend() -> None:
    """Under policy-v3 a low-risk profile change gets the floor's OTP, and no suspension."""
    runtime = _runtime(POLICY_V3)
    decision = await _decide(runtime, _profile_change())
    assert decision["selected_factor"] == "otp_whatsapp"  # v3: the floor's OTP
    assert await runtime.inspection.challenges.otp_suspensions(SUBJECT) == ()


async def test_no_enrolled_face_sends_the_profile_change_to_manual_review() -> None:
    runtime = _runtime()
    event = _profile_change("subj-demo-no-face")
    decision = await _decide(runtime, event)
    assert decision["outcome"] == "manual_review"
    assert decision["selected_factor"] is None
    assert decision["challenge_id"] is None
    assert decision["reason_codes"][-1] == FACE_NOT_ENROLLED
    payload = await _payload(runtime, event.event_id, "decision")
    assert payload["face_enrollment"]["enrolled"] is False
    assert payload["face_enrollment"]["status"] == "ok"


async def test_enrollment_lookup_down_keeps_the_face_challenge() -> None:
    """No answer is not an allow: the face challenge stays and still has to be passed."""
    runtime = _runtime()
    runtime.decisions.enricher.face = BiometricsSimulator(config=SimulatorConfig(failure_rate=1.0))
    event = _profile_change()
    decision = await _decide(runtime, event)
    assert decision["outcome"] == "step_up"
    assert decision["selected_factor"] == "face_biometrics"
    payload = await _payload(runtime, event.event_id, "decision")
    assert payload["face_enrollment"]["enrolled"] is None
    assert payload["face_enrollment"]["status"] == "error"


async def test_enrollment_is_only_checked_where_the_policy_asks() -> None:
    """A login that asks for face (OTP suspended) does not look the enrollment up."""
    runtime = _runtime()
    await _fail_face_on_profile_change(runtime)
    login = _login("subj-synthetic-0001")
    await _decide(runtime, login)
    assert (await _payload(runtime, login.event_id, "decision"))["face_enrollment"] is None


async def test_enricher_without_a_face_provider_answers_nothing() -> None:
    runtime = _runtime()
    runtime.decisions.enricher.face = None
    result = await runtime.decisions.enricher.face_enrollment(_profile_change())
    assert result.enrolled is None
    assert result.outcome.provider == "face-enrollment"


async def test_biometrics_simulator_enrollment() -> None:
    sim = BiometricsSimulator(not_enrolled=frozenset({"subj-x"}), failing_keys=frozenset({"y"}))
    assert not (await sim.enrollment("subj-x")).enrolled
    assert (await sim.enrollment("subj-z")).enrolled
    with pytest.raises(ProviderError):
        await sim.enrollment("y")


# -- manual restore (product owner: only face or a manual analysis lifts it) ----------------
def test_an_event_has_one_cause_and_an_analyst_only_restores() -> None:
    base = {
        "suspension_event_id": uuid4(),
        "subject_id": SUBJECT,
        "event_id": uuid4(),
        "occurred_at": FIXED_NOW,
    }
    manual = OtpSuspensionEvent(kind=SuspensionKind.RESTORED, reviewer="analyst-01", **base)
    assert manual.challenge_id is None
    with pytest.raises(ValidationError, match="either"):
        OtpSuspensionEvent(kind=SuspensionKind.RESTORED, **base)
    with pytest.raises(ValidationError, match="either"):
        OtpSuspensionEvent(kind=SuspensionKind.RESTORED, reviewer="a", challenge_id=uuid4(), **base)
    with pytest.raises(ValidationError, match="only restore"):
        OtpSuspensionEvent(kind=SuspensionKind.SUSPENDED, reviewer="analyst-01", **base)


async def test_an_analyst_lifts_a_suspension_after_manual_analysis() -> None:
    runtime = _runtime()
    store = runtime.inspection.challenges
    service = OtpSuspensionService(suspensions=store, journal=runtime.decisions.journal)
    with pytest.raises(NotSuspendedError):
        await service.restore(SUBJECT, reviewer="analyst-01")

    await _fail_face_on_profile_change(runtime)
    assert (await _decide(runtime, _login()))["selected_factor"] == "face_biometrics"
    event = await service.restore(SUBJECT, reviewer="analyst-01")
    assert event.kind is SuspensionKind.RESTORED
    assert event.reviewer == "analyst-01"
    assert [e.kind for e in await service.history(SUBJECT)] == [
        SuspensionKind.SUSPENDED,
        SuspensionKind.RESTORED,
    ]
    (entry,) = await runtime.inspection.audit.for_event(event.event_id)
    assert entry.type == OTP_RESTORE_AUDIT_TYPE
    assert entry.payload["reviewer"] == "analyst-01"
    assert entry.payload["reason_codes"] == ["OTP_RESTORED_BY_ANALYST"]
    assert (await _decide(runtime, _login()))["selected_factor"] == "otp_whatsapp"
    with pytest.raises(NotSuspendedError):  # nothing left to restore
        await service.restore(SUBJECT, reviewer="analyst-01")


def test_format_history() -> None:
    suspended = _suspension(SuspensionKind.SUSPENDED, 1)
    text = format_history(SUBJECT, [suspended])
    assert text.splitlines()[0] == f"subject {SUBJECT}: OTP suspended"
    assert f"challenge {suspended.challenge_id}" in text
    manual = OtpSuspensionEvent(
        suspension_event_id=uuid4(),
        subject_id=SUBJECT,
        kind=SuspensionKind.RESTORED,
        reviewer="analyst-01",
        event_id=uuid4(),
        occurred_at=FIXED_NOW + timedelta(minutes=2),
    )
    text = format_history(SUBJECT, [suspended, manual])
    assert "OTP active" in text
    assert "analyst analyst-01" in text
