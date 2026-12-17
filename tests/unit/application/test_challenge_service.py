import asyncio
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest

from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
from orchestrator.adapters.consumer_registry_memory import synthetic_registry
from orchestrator.adapters.cost_ledger_memory import InMemoryCostLedger
from orchestrator.adapters.decision_journal_memory import InMemoryDecisionJournal
from orchestrator.adapters.factor_simulators import (
    DEMO_OTP_CODE,
    DEMO_TRANSACTIONAL_PASSWORD,
    BiometricsSimulator,
    OtpSimulator,
    TransactionalPasswordSimulator,
)
from orchestrator.adapters.idempotency_memory import InMemoryIdempotencyStore
from orchestrator.adapters.price_catalog_memory import synthetic_price_catalog
from orchestrator.adapters.simulators import SimulatorConfig
from orchestrator.application.challenge_service import ChallengeService
from orchestrator.domain.audit import verify_chain
from orchestrator.domain.challenge import (
    DEFAULT_TTL,
    Challenge,
    ChallengeError,
    ChallengeNotFoundError,
)
from orchestrator.domain.enums import (
    AssuranceLevel,
    CostCategory,
    FactorType,
    ProviderStatus,
    UseCase,
)
from orchestrator.domain.factor_results import BiometricVerification, OtpDispatch
from tests.factories import EVENT_ID, FIXED_NOW, make_context

CID = UUID("00000000-0000-4000-8000-0000000000c1")
F = FactorType


@dataclass
class _Clock:
    now: datetime = FIXED_NOW

    def __call__(self) -> datetime:
        return self.now


@dataclass
class _Ids:
    n: int = 100

    def __call__(self) -> UUID:
        self.n += 1
        return UUID(int=self.n)


@dataclass
class _Harness:
    service: ChallengeService
    journal: InMemoryDecisionJournal
    clock: _Clock
    keys: list[str] = field(default_factory=list)

    def key(self) -> str:
        self.keys.append(f"k-{len(self.keys)}")
        return self.keys[-1]

    async def dispatch(self, consumer: str = "cards-app") -> dict[str, Any]:
        return (await self.service.dispatch(consumer, CID, self.key())).response

    async def verify(self, factor: FactorType, answer: str) -> dict[str, Any]:
        return (await self.service.verify("cards-app", CID, factor, answer, self.key())).response

    async def costs(self) -> list[Any]:
        return list(await self.journal.costs.for_event(EVENT_ID))


async def _harness(
    *,
    factor: FactorType = F.OTP_WHATSAPP,
    assurance: AssuranceLevel = AssuranceLevel.SUBSTANTIAL,
    use_case: UseCase = UseCase.LOGIN,
    otp: Any = None,
    biometrics: Any = None,
    timeout_ms: int = 1000,
    consumers: Any = None,
    locks: Any = None,
) -> _Harness:
    clock = _Clock()
    journal = InMemoryDecisionJournal(InMemoryAuditLog(), InMemoryCostLedger())
    challenge = Challenge(
        challenge_id=CID,
        event_id=EVENT_ID,
        context=make_context(use_case=use_case),
        subject_id="subj-1",
        required_assurance=assurance,
        initial_factor=factor,
        created_at=FIXED_NOW,
        expires_at=FIXED_NOW + DEFAULT_TTL,
    )
    await journal.record(
        cost_events=(),
        audit_id=UUID(int=1),
        audit_type="decision",
        event_id=EVENT_ID,
        payload={},
        timestamp=FIXED_NOW,
        challenge=challenge,
    )
    service = ChallengeService(
        challenges=journal.challenges,
        otp=otp or OtpSimulator(),
        biometrics=biometrics
        or BiometricsSimulator(overrides={"cap-ok": True, "cap-spoof": False}),
        password=TransactionalPasswordSimulator(),
        prices=synthetic_price_catalog(),
        consumers=consumers or synthetic_registry(),
        journal=journal,
        idempotency=InMemoryIdempotencyStore(),
        locks=locks or InMemoryIdempotencyStore(),
        timeout_ms=timeout_ms,
        clock=clock,
        id_factory=_Ids(),
    )
    return _Harness(service=service, journal=journal, clock=clock)


# --- OTP happy path and billing -----------------------------------------------------------


async def test_otp_dispatch_then_correct_code_allows() -> None:
    h = await _harness()
    sent = await h.dispatch()
    assert sent["status"] == "pending"
    assert sent["dispatched"] is True
    assert sent["last_attempt"] == {"kind": "dispatch", "factor": "otp_whatsapp", "result": "sent"}
    assert sent["attempt_cost_brl"] == "0.0500"

    done = await h.verify(F.OTP_WHATSAPP, DEMO_OTP_CODE)
    assert done["status"] == "passed"
    assert done["final_outcome"] == "allow"
    assert done["attempt_cost_brl"] == "0.0000"  # OTP is billed on send only

    (cost,) = await h.costs()
    assert cost.category is CostCategory.FACTOR
    assert cost.item == "otp_whatsapp"
    assert cost.provider == "otp-sim"
    assert cost.cost_brl == Decimal("0.0500")
    assert cost.context.cost_center == "CC-4120"
    assert cost.triggered_by_event_id == EVENT_ID


async def test_each_step_is_audited_on_the_decision_chain_without_the_answer() -> None:
    h = await _harness()
    await h.dispatch()
    await h.verify(F.OTP_WHATSAPP, DEMO_OTP_CODE)
    entries = await h.journal.audit.for_event(EVENT_ID)
    assert [e.type for e in entries] == ["decision", "challenge_dispatch", "challenge_verify"]
    assert verify_chain(await h.journal.audit.read())
    last: Any = entries[-1].payload
    assert last["status_after"] == "passed"
    assert last["final_outcome"] == "allow"
    assert DEMO_OTP_CODE not in str([e.payload for e in entries])


async def test_wrong_code_three_times_denies() -> None:
    h = await _harness()
    await h.dispatch()
    first = await h.verify(F.OTP_WHATSAPP, "000000")
    assert first["status"] == "pending"
    assert first["remaining_attempts"] == 2
    await h.verify(F.OTP_WHATSAPP, "000000")
    last = await h.verify(F.OTP_WHATSAPP, "000000")
    assert last["status"] == "failed"
    assert last["final_outcome"] == "deny"
    assert last["reason_codes"] == ["CHALLENGE_MAX_ATTEMPTS"]
    with pytest.raises(ChallengeError) as exc:
        await h.verify(F.OTP_WHATSAPP, DEMO_OTP_CODE)
    assert exc.value.code == "CHALLENGE_CLOSED"


async def test_credit_failure_goes_to_manual_review() -> None:
    h = await _harness(use_case=UseCase.CREDIT_REQUEST)
    await h.dispatch()
    for _ in range(3):
        result = await h.verify(F.OTP_WHATSAPP, "000000")
    assert result["final_outcome"] == "manual_review"


async def test_verify_before_dispatch_is_refused_and_not_recorded() -> None:
    h = await _harness()
    with pytest.raises(ChallengeError) as exc:
        await h.verify(F.OTP_WHATSAPP, DEMO_OTP_CODE)
    assert exc.value.code == "CHALLENGE_NOT_DISPATCHED"
    assert await h.journal.challenges.attempts(CID) == ()


async def test_resend_is_billed_and_capped() -> None:
    h = await _harness()
    for _ in range(3):
        await h.dispatch()
    with pytest.raises(ChallengeError) as exc:
        await h.dispatch()
    assert exc.value.code == "CHALLENGE_DISPATCH_LIMIT"
    assert len(await h.costs()) == 3


async def test_expired_challenge_is_closed() -> None:
    h = await _harness()
    await h.dispatch()
    h.clock.now = FIXED_NOW + DEFAULT_TTL
    view = await h.service.view("cards-app", CID)
    assert view["status"] == "expired"
    assert view["final_outcome"] == "deny"
    with pytest.raises(ChallengeError) as exc:
        await h.verify(F.OTP_WHATSAPP, DEMO_OTP_CODE)
    assert exc.value.code == "CHALLENGE_CLOSED"


# --- fallback (item B) --------------------------------------------------------------------


async def test_whatsapp_outage_falls_back_to_sms_in_one_call() -> None:
    h = await _harness(otp=OtpSimulator(unavailable_channels=frozenset({F.OTP_WHATSAPP})))
    sent = await h.dispatch()
    assert sent["active_factor"] == "otp_sms"
    assert sent["dispatched"] is True
    assert sent["attempt_cost_brl"] == "0.0900"  # only the effective send is billed
    kinds = [
        (a.kind.value, a.factor.value, a.result.value)
        for a in await h.journal.challenges.attempts(CID)
    ]
    assert kinds == [
        ("dispatch", "otp_whatsapp", "delivery_failed"),
        ("fallback", "otp_sms", "switched"),
        ("dispatch", "otp_sms", "sent"),
    ]
    assert (await h.verify(F.OTP_SMS, DEMO_OTP_CODE))["final_outcome"] == "allow"
    assert [c.item for c in await h.costs()] == ["otp_sms"]


async def test_all_otp_down_falls_back_to_biometrics() -> None:
    otp = OtpSimulator(unavailable_channels=frozenset({F.OTP_WHATSAPP, F.OTP_SMS}))
    h = await _harness(otp=otp)
    sent = await h.dispatch()
    assert sent["active_factor"] == "face_biometrics"
    assert sent["dispatched"] is False
    assert sent["attempt_cost_brl"] == "0.0000"
    done = await h.verify(F.FACE_BIOMETRICS, "cap-ok")
    assert done["final_outcome"] == "allow"
    assert [c.item for c in await h.costs()] == ["face_biometrics"]


async def test_no_factor_left_fails_safe() -> None:
    otp = OtpSimulator(unavailable_channels=frozenset({F.OTP_WHATSAPP, F.OTP_SMS}))
    h = await _harness(otp=otp, assurance=AssuranceLevel.SUBSTANTIAL)
    h.service.factor_catalog = tuple(
        s for s in h.service.factor_catalog if s.factor is not F.FACE_BIOMETRICS
    )
    result = await h.dispatch()
    assert result["status"] == "failed"
    assert result["final_outcome"] == "deny"
    assert result["reason_codes"] == ["CHALLENGE_NO_FACTOR_AVAILABLE"]
    assert await h.costs() == []


# --- biometrics and password --------------------------------------------------------------


async def test_biometrics_billed_per_completed_verification() -> None:
    h = await _harness(factor=F.FACE_BIOMETRICS, assurance=AssuranceLevel.HIGH)
    spoof = await h.verify(F.FACE_BIOMETRICS, "cap-spoof")
    assert spoof["status"] == "pending"
    assert spoof["attempt_cost_brl"] == "0.6000"
    ok = await h.verify(F.FACE_BIOMETRICS, "cap-ok")
    assert ok["final_outcome"] == "allow"
    assert len(await h.costs()) == 2
    entries = await h.journal.audit.for_event(EVENT_ID)
    payload: Any = entries[-1].payload
    assert payload["liveness_score"] >= 0.85
    assert payload["attempts"][0]["provider_reference"].startswith("bio-")


async def test_password_is_free() -> None:
    h = await _harness(factor=F.TRANSACTIONAL_PASSWORD, assurance=AssuranceLevel.LOW)
    assert (await h.verify(F.TRANSACTIONAL_PASSWORD, "0000"))["remaining_attempts"] == 2
    done = await h.verify(F.TRANSACTIONAL_PASSWORD, DEMO_TRANSACTIONAL_PASSWORD)
    assert done["final_outcome"] == "allow"
    assert await h.costs() == []


async def test_password_dispatch_is_not_allowed() -> None:
    h = await _harness(factor=F.TRANSACTIONAL_PASSWORD, assurance=AssuranceLevel.LOW)
    with pytest.raises(ChallengeError) as exc:
        await h.dispatch()
    assert exc.value.code == "CHALLENGE_NOT_DISPATCHABLE"


# --- provider failures --------------------------------------------------------------------


async def test_provider_error_on_verify_is_recorded_not_counted_not_billed() -> None:
    h = await _harness(
        factor=F.FACE_BIOMETRICS,
        assurance=AssuranceLevel.HIGH,
        biometrics=BiometricsSimulator(config=SimulatorConfig(failure_rate=1.0)),
    )
    result = await h.verify(F.FACE_BIOMETRICS, "cap-ok")
    assert result["status"] == "pending"
    assert result["remaining_attempts"] == 3
    assert result["last_attempt"]["result"] == "provider_error"
    assert await h.costs() == []


class _SlowOtp(OtpSimulator):
    async def send(self, *args: Any) -> OtpDispatch:
        await asyncio.sleep(1)
        raise AssertionError("unreachable")  # pragma: no cover


class _SlowBiometrics(BiometricsSimulator):
    async def verify(self, subject_id: str, capture_reference: str) -> BiometricVerification:
        await asyncio.sleep(1)
        raise AssertionError("unreachable")  # pragma: no cover


async def test_timeouts_count_as_provider_failures() -> None:
    h = await _harness(otp=_SlowOtp(), timeout_ms=10)
    sent = await h.dispatch()
    assert sent["active_factor"] == "face_biometrics"  # both OTP channels timed out
    h2 = await _harness(
        factor=F.FACE_BIOMETRICS,
        assurance=AssuranceLevel.HIGH,
        biometrics=_SlowBiometrics(),
        timeout_ms=10,
    )
    assert (await h2.verify(F.FACE_BIOMETRICS, "x"))["last_attempt"]["result"] == "provider_error"
    # Each provider call is recorded with its status and latency (ADR-0030).
    dispatches = [a for a in await h.journal.challenges.attempts(CID) if a.kind.value == "dispatch"]
    assert {(a.provider, a.provider_status) for a in dispatches} == {
        ("otp-sim", ProviderStatus.TIMEOUT)
    }
    assert all(a.latency_ms is not None and a.latency_ms >= 10 for a in dispatches)
    (verify,) = await h2.journal.challenges.attempts(CID)
    assert (verify.provider, verify.provider_status) == ("biometrics-sim", ProviderStatus.TIMEOUT)


async def test_attempts_record_the_provider_call_and_the_audit_its_context() -> None:
    h = await _harness()
    await h.dispatch()
    await h.verify(F.OTP_WHATSAPP, DEMO_OTP_CODE)
    attempts = await h.journal.challenges.attempts(CID)
    assert [(a.kind.value, a.provider, a.provider_status) for a in attempts] == [
        ("dispatch", "otp-sim", ProviderStatus.OK),
        ("verify", "otp-sim", ProviderStatus.OK),
    ]
    entries = await h.journal.audit.for_event(EVENT_ID)
    payload: Any = entries[-1].payload
    assert payload["context"]["cost_center"] == "CC-4120"
    assert payload["attempts"][0]["latency_ms"] >= 0


# --- ownership, idempotency, concurrency --------------------------------------------------


async def test_other_consumer_sees_not_found() -> None:
    h = await _harness()
    with pytest.raises(ChallengeNotFoundError):
        await h.service.view("pix-app", CID)
    with pytest.raises(ChallengeNotFoundError):
        await h.dispatch(consumer="pix-app")
    with pytest.raises(ChallengeNotFoundError):
        await h.service.view("cards-app", UUID(int=999))


async def test_same_key_replays_without_new_attempt_or_cost() -> None:
    h = await _harness()
    first = await h.service.dispatch("cards-app", CID, "same")
    second = await h.service.dispatch("cards-app", CID, "same")
    assert second.replayed
    assert second.response == first.response
    assert len(await h.costs()) == 1
    assert len(await h.journal.challenges.attempts(CID)) == 1


async def test_verify_replay_ignores_answer_in_fingerprint() -> None:
    h = await _harness()
    await h.dispatch()
    first = await h.service.verify("cards-app", CID, F.OTP_WHATSAPP, "000000", "v1")
    again = await h.service.verify("cards-app", CID, F.OTP_WHATSAPP, DEMO_OTP_CODE, "v1")
    assert again.replayed
    assert again.response == first.response


async def test_concurrent_writer_conflict_is_reported() -> None:
    h = await _harness()
    await h.dispatch()
    stale = await h.journal.challenges.attempts(CID)

    class _StaleStore:
        async def get(self, challenge_id: UUID) -> Challenge | None:
            return await h.journal.challenges.get(challenge_id)

        async def attempts(self, challenge_id: UUID) -> Any:
            return stale

    await h.verify(F.OTP_WHATSAPP, "000000")  # another writer took seq 2
    h.service.challenges = _StaleStore()
    with pytest.raises(ChallengeError) as exc:
        await h.verify(F.OTP_WHATSAPP, DEMO_OTP_CODE)
    assert exc.value.code == "CHALLENGE_CONCURRENT_ATTEMPT"


async def test_factor_cost_counts_against_the_budget_without_changing_the_flow() -> None:
    from orchestrator.adapters.consumer_registry_memory import (
        SYNTHETIC_CONSUMERS,
        InMemoryConsumerRegistry,
    )

    tiny = SYNTHETIC_CONSUMERS[0].model_copy(update={"monthly_budget_brl": Decimal("0.0400")})
    h = await _harness(consumers=InMemoryConsumerRegistry([tiny]))
    sent = await h.dispatch()
    assert sent["dispatched"] is True  # over budget, the OTP is still sent
    assert (await h.verify(F.OTP_WHATSAPP, DEMO_OTP_CODE))["final_outcome"] == "allow"

    (cost,) = await h.costs()
    assert cost.over_budget is True
    alerts = await h.journal.costs.budget_alerts()
    assert [(a.cost_center, a.threshold_pct) for a in alerts] == [("CC-4120", 80), ("CC-4120", 100)]
    dispatch_entry = (await h.journal.audit.for_event(EVENT_ID))[1]
    payload: Any = dispatch_entry.payload
    assert payload["budget"]["over_budget_cost_event_ids"] == [str(cost.cost_event_id)]


# --- review fixes: registered consumer, one provider call per challenge at a time ----------


async def test_inactive_or_unknown_consumer_cannot_use_its_challenges() -> None:
    from orchestrator.adapters.consumer_registry_memory import (
        SYNTHETIC_CONSUMERS,
        InMemoryConsumerRegistry,
    )
    from orchestrator.domain.errors import ConsumerRejectedError

    cards = SYNTHETIC_CONSUMERS[0]
    registry = InMemoryConsumerRegistry([cards.model_copy(update={"active": False})])
    h = await _harness(consumers=registry)
    for call in (
        lambda: h.service.view("cards-app", CID),
        lambda: h.dispatch(),
        lambda: h.verify(F.OTP_WHATSAPP, DEMO_OTP_CODE),
    ):
        with pytest.raises(ConsumerRejectedError) as exc:
            await call()
        assert exc.value.code == "CONSUMER_INACTIVE"
    assert await h.costs() == []
    assert await h.journal.challenges.attempts(CID) == ()

    unknown = await _harness(consumers=InMemoryConsumerRegistry([]))
    with pytest.raises(ConsumerRejectedError) as exc:
        await unknown.dispatch()
    assert exc.value.code == "UNKNOWN_CONSUMER"


class _GatedBiometrics:
    """Counts provider calls; each one waits until the test lets it finish."""

    name = "gated-biometrics"

    def __init__(self) -> None:
        self.calls = 0
        self.release = asyncio.Event()

    async def verify(self, subject_id: str, capture_reference: str) -> BiometricVerification:
        self.calls += 1
        await self.release.wait()
        return BiometricVerification(passed=False, provider_reference="bio-1", liveness_score=0.1)


async def test_concurrent_verification_calls_the_provider_once() -> None:
    bio = _GatedBiometrics()
    h = await _harness(factor=F.FACE_BIOMETRICS, assurance=AssuranceLevel.HIGH, biometrics=bio)
    first = asyncio.create_task(h.verify(F.FACE_BIOMETRICS, "cap-a"))
    await asyncio.sleep(0)  # the first request now holds the lock, inside the provider call
    with pytest.raises(ChallengeError) as exc:
        await h.verify(F.FACE_BIOMETRICS, "cap-b")
    assert exc.value.code == "CHALLENGE_BUSY"
    bio.release.set()
    assert (await first)["last_attempt"]["result"] == "rejected"
    assert bio.calls == 1  # the provider billed once, and the ledger holds exactly that charge
    assert len(await h.costs()) == 1


async def test_lock_is_released_after_success_and_failure() -> None:
    locks = InMemoryIdempotencyStore()
    h = await _harness(locks=locks)
    await h.dispatch()
    with pytest.raises(ChallengeError):  # wrong factor: the step fails inside the lock
        await h.verify(F.OTP_SMS, DEMO_OTP_CODE)
    assert (await h.verify(F.OTP_WHATSAPP, DEMO_OTP_CODE))["final_outcome"] == "allow"
    assert await locks.reserve("challenge:lock", str(CID), "lock") is None  # free again


async def test_busy_request_releases_its_idempotency_key_for_a_retry() -> None:
    locks = InMemoryIdempotencyStore()
    h = await _harness(locks=locks)
    await locks.reserve("challenge:lock", str(CID), "lock")  # another worker holds it
    with pytest.raises(ChallengeError) as exc:
        await h.service.dispatch("cards-app", CID, "retry-me")
    assert exc.value.code == "CHALLENGE_BUSY"
    await locks.release("challenge:lock", str(CID))
    assert (await h.service.dispatch("cards-app", CID, "retry-me")).response["dispatched"]
