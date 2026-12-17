from decimal import Decimal
from typing import Any

import pytest

from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
from orchestrator.adapters.consumer_registry_memory import synthetic_registry
from orchestrator.adapters.cost_ledger_memory import InMemoryCostLedger
from orchestrator.adapters.decision_journal_memory import InMemoryDecisionJournal
from orchestrator.adapters.idempotency_memory import InMemoryIdempotencyStore
from orchestrator.adapters.policy_registry_memory import InMemoryPolicyRegistry
from orchestrator.adapters.price_catalog_memory import synthetic_price_catalog
from orchestrator.adapters.simulators import (
    BureauSimulator,
    DeviceFingerprintSimulator,
    SimulatorConfig,
)
from orchestrator.application.decision_service import DecisionService
from orchestrator.application.enrichment import Enricher
from orchestrator.domain.audit import verify_chain
from orchestrator.domain.consumer import ConsumerRejection
from orchestrator.domain.enums import AssuranceLevel, FactorType, UseCase
from orchestrator.domain.errors import ConsumerRejectedError
from orchestrator.domain.factors import FACTOR_CATALOG_V1
from orchestrator.domain.signals import DeviceSignals
from tests.factories import FIXED_NOW, make_context, make_event


class _Service(DecisionService):
    """Test handle exposing the in-memory stores behind the journal."""

    @property
    def audit(self) -> InMemoryAuditLog:
        assert isinstance(self.journal, InMemoryDecisionJournal)
        return self.journal.audit

    @property
    def costs(self) -> InMemoryCostLedger:
        assert isinstance(self.journal, InMemoryDecisionJournal)
        return self.journal.costs


def _service(
    *,
    failure_rate: float = 0.0,
    device_overrides: dict[str, DeviceSignals] | None = None,
    **kw: Any,
) -> _Service:
    prices = synthetic_price_catalog()
    cfg = SimulatorConfig(failure_rate=failure_rate)
    kw.setdefault("policies", InMemoryPolicyRegistry())
    return _Service(
        consumers=synthetic_registry(),
        enricher=Enricher(
            device=DeviceFingerprintSimulator(config=cfg, overrides=device_overrides or {}),
            bureau=BureauSimulator(config=cfg),
            prices=prices,
            timeout_ms=100,
            clock=lambda: FIXED_NOW,
        ),
        prices=prices,
        journal=InMemoryDecisionJournal(InMemoryAuditLog(), InMemoryCostLedger()),
        idempotency=InMemoryIdempotencyStore(),
        clock=lambda: FIXED_NOW,
        **kw,
    )


async def test_low_risk_login_is_allowed_frictionless() -> None:
    service = _service()
    result = await service.decide(make_event())
    assert result.response["outcome"] == "allow"
    assert result.response["selected_factor"] is None
    assert result.response["enrichment_cost_brl"] == "0.4300"
    assert result.response["estimated_factor_cost_brl"] == "0.0000"
    assert result.response["estimated_total_cost_brl"] == "0.4300"
    assert not result.replayed


async def test_decision_writes_costs_and_audit_for_triggering_consumer() -> None:
    service = _service()
    event = make_event()
    await service.decide(event)
    costs = await service.costs.for_event(event.event_id)
    assert {c.context.cost_center for c in costs} == {"CC-4120"}
    entries = await service.audit.for_event(event.event_id)
    assert len(entries) == 1
    payload: Any = entries[0].payload
    assert payload["decision"]["outcome"] == "allow"
    assert payload["assessment"]["scorer_version"] == "rules-v1"
    assert sorted(payload["cost_event_ids"]) == sorted(str(c.cost_event_id) for c in costs)
    assert verify_chain(await service.audit.read())


async def test_replay_does_not_bill_or_audit_twice() -> None:
    service = _service()
    event = make_event()
    first = await service.decide(event)
    second = await service.decide(event)
    assert second.replayed
    assert second.response == first.response
    assert len(await service.costs.for_event(event.event_id)) == 2
    assert len(await service.audit.read()) == 1


async def test_risky_device_gets_step_up_with_cheapest_factor() -> None:
    risky = DeviceSignals(
        device_id="dev-synthetic-0001", trust_score=0.9, device_age_days=1, is_rooted=True
    )
    service = _service(device_overrides={"dev-synthetic-0001": risky})
    result = await service.decide(make_event())
    assert result.response["outcome"] == "step_up"
    assert result.response["required_assurance"] == "low"
    assert result.response["selected_factor"] == FactorType.TRANSACTIONAL_PASSWORD.value
    assert result.response["reason_codes"] == ["DEVICE_ROOTED", "DEVICE_NEW"]


async def test_providers_down_login_fails_safe_with_more_friction() -> None:
    result = await _service(failure_rate=1.0).decide(make_event())
    assert result.response["degraded"] is True
    assert result.response["outcome"] == "step_up"
    assert result.response["selected_factor"] == FactorType.OTP_WHATSAPP.value
    assert result.response["enrichment_cost_brl"] == "0.0000"
    assert result.response["estimated_factor_cost_brl"] == "0.0526"
    assert result.response["estimated_total_cost_brl"] == "0.0526"


async def test_providers_down_high_value_pix_is_denied() -> None:
    event = make_event(
        use_case=UseCase.PIX,
        value_brl=Decimal("2500.00"),
        context=make_context(
            consumer_id="pix-app",
            cost_center="CC-3300",
            business_unit="payments",
            use_case=UseCase.PIX,
        ),
    )
    result = await _service(failure_rate=1.0).decide(event)
    assert result.response["outcome"] == "deny"


async def test_no_eligible_factor_never_fails_open() -> None:
    weak_catalog = tuple(s for s in FACTOR_CATALOG_V1 if s.assurance <= AssuranceLevel.LOW)
    service = _service(failure_rate=1.0, factor_catalog=weak_catalog)
    result = await service.decide(make_event())
    assert result.response["outcome"] == "deny"
    assert "NO_ELIGIBLE_FACTOR" in result.response["reason_codes"]  # type: ignore[operator]


async def test_unregistered_consumer_is_rejected_before_any_cost() -> None:
    service = _service()
    event = make_event(context=make_context(consumer_id="ghost"))
    with pytest.raises(ConsumerRejectedError) as exc:
        await service.decide(event)
    assert exc.value.code == ConsumerRejection.UNKNOWN_CONSUMER
    assert await service.costs.for_event(event.event_id) == ()
    assert await service.audit.read() == ()


async def test_factor_estimate_is_reported_and_audited_but_not_billed() -> None:
    risky = DeviceSignals(
        device_id="dev-synthetic-0001",
        trust_score=0.9,
        device_age_days=400,
        is_emulator=True,
    )
    service = _service(device_overrides={"dev-synthetic-0001": risky})
    event = make_event()
    result = await service.decide(event)
    assert result.response["selected_factor"] == FactorType.OTP_WHATSAPP.value
    assert result.response["estimated_factor_cost_brl"] == "0.0526"
    assert result.response["estimated_total_cost_brl"] == "0.4826"
    costs = await service.costs.for_event(event.event_id)
    assert {c.item for c in costs} == {"device_lookup", "bureau_check"}
    payload: Any = (await service.audit.for_event(event.event_id))[0].payload
    assert payload["cost_estimate"]["estimated_factor_cost_brl"] == "0.0526"


async def test_step_up_opens_a_challenge_with_the_decision() -> None:
    risky = DeviceSignals(
        device_id="dev-synthetic-0001", trust_score=0.9, device_age_days=1, is_rooted=True
    )
    service = _service(device_overrides={"dev-synthetic-0001": risky})
    event = make_event()
    result = await service.decide(event)
    assert isinstance(service.journal, InMemoryDecisionJournal)
    challenge_id = result.response["challenge_id"]
    assert isinstance(challenge_id, str)
    from uuid import UUID

    challenge = await service.journal.challenges.get(UUID(challenge_id))
    assert challenge is not None
    assert challenge.event_id == event.event_id
    assert challenge.context == event.context
    assert challenge.subject_id == event.subject_id
    assert challenge.initial_factor is FactorType.TRANSACTIONAL_PASSWORD
    assert challenge.required_assurance is AssuranceLevel.LOW
    assert result.response["challenge_expires_at"] == challenge.expires_at.isoformat()
    (entry,) = await service.audit.for_event(event.event_id)
    payload: Any = entry.payload
    assert payload["challenge_id"] == challenge_id


async def test_allow_opens_no_challenge() -> None:
    result = await _service().decide(make_event())
    assert result.response["challenge_id"] is None
    assert result.response["challenge_expires_at"] is None


async def test_consumer_override_tightens_decision_and_version_is_audited() -> None:
    from orchestrator.adapters.consumer_registry_memory import (
        SYNTHETIC_CONSUMERS,
        InMemoryConsumerRegistry,
    )
    from orchestrator.domain.consumer import ConsumerPolicyOverride

    cards = SYNTHETIC_CONSUMERS[0].model_copy(
        update={
            "version": 3,
            "policy_overrides": {
                UseCase.LOGIN: ConsumerPolicyOverride(min_assurance=AssuranceLevel.SUBSTANTIAL)
            },
        }
    )
    service = _service()
    service.consumers = InMemoryConsumerRegistry([cards])
    event = make_event()
    result = await service.decide(event)
    assert result.response["outcome"] == "step_up"
    assert result.response["required_assurance"] == "substantial"
    assert "CONSUMER_POLICY_APPLIED" in result.response["reason_codes"]  # type: ignore[operator]
    (entry,) = await service.audit.for_event(event.event_id)
    payload: Any = entry.payload
    assert payload["consumer_version"] == 3


def _strict_login(version: str) -> Any:
    from orchestrator.domain.policy import POLICY_V1, ScoreBand, UseCasePolicy, step_up

    login = UseCasePolicy(
        bands=(ScoreBand(max_score=100, spec=step_up(AssuranceLevel.HIGH)),),
        min_confidence=0.7,
        on_degraded=step_up(AssuranceLevel.HIGH),
    )
    return POLICY_V1.model_copy(
        update={"version": version, "use_cases": {**POLICY_V1.use_cases, UseCase.LOGIN: login}}
    )


def _with_shadow(shadow: Any) -> _Service:
    from orchestrator.domain.policy import POLICY_V1
    from orchestrator.domain.policy_lifecycle import PolicySet

    return _service(policies=InMemoryPolicyRegistry(PolicySet(active=POLICY_V1, shadow=shadow)))


async def test_without_shadow_the_audit_records_none() -> None:
    service = _service()
    event = make_event()
    result = await service.decide(event)
    assert "shadow" not in result.response
    (entry,) = await service.audit.for_event(event.event_id)
    payload: Any = entry.payload
    assert payload["shadow"] is None


async def test_shadow_result_goes_to_audit_only() -> None:
    baseline = _service()
    shadowed = _with_shadow(_strict_login("policy-strict"))
    event = make_event()
    base = await baseline.decide(event)
    result = await shadowed.decide(event)

    # The response, the bill and the challenge come from the active policy only.
    assert result.response == base.response
    assert result.response["outcome"] == "allow"
    assert result.response["policy_version"] == "policy-v1"
    assert result.response["challenge_id"] is None
    assert len(await shadowed.costs.for_event(event.event_id)) == len(
        await baseline.costs.for_event(event.event_id)
    )

    (entry,) = await shadowed.audit.for_event(event.event_id)
    payload: Any = entry.payload
    assert payload["shadow"] == {
        "policy_version": "policy-strict",
        "outcome": "step_up",
        "required_assurance": "high",
        "selected_factor": "face_biometrics",
        "reason_codes": [],
        "estimated_factor_cost_brl": "0.6667",
        "diverges": True,
        "divergence": ["outcome", "required_assurance", "selected_factor"],
        "pix_limit": None,
        "otp_suspended": None,
        "sim_check": None,
        "face_enrollment": None,
        "face_onboarding": None,
    }
    assert verify_chain(await shadowed.audit.read())


async def test_identical_shadow_does_not_diverge() -> None:
    from orchestrator.domain.policy import POLICY_V1

    service = _with_shadow(POLICY_V1.model_copy(update={"version": "policy-v1-copy"}))
    event = make_event()
    await service.decide(event)
    (entry,) = await service.audit.for_event(event.event_id)
    payload: Any = entry.payload
    assert payload["shadow"]["diverges"] is False
    assert payload["shadow"]["divergence"] == []
    assert payload["shadow"]["outcome"] == "allow"


async def test_failing_shadow_never_fails_the_decision(monkeypatch: pytest.MonkeyPatch) -> None:
    from orchestrator.application import decision_service
    from orchestrator.domain.policy import evaluate as real

    def flaky(event: Any, assessment: Any, policy: Any, **kw: Any) -> Any:
        if policy.version == "policy-broken":
            msg = "boom"
            raise RuntimeError(msg)
        return real(event, assessment, policy, **kw)

    monkeypatch.setattr(decision_service, "evaluate", flaky)
    service = _with_shadow(_strict_login("policy-broken"))
    event = make_event()
    result = await service.decide(event)
    assert result.response["outcome"] == "allow"
    (entry,) = await service.audit.for_event(event.event_id)
    payload: Any = entry.payload
    assert payload["shadow"] == {"policy_version": "policy-broken", "error": "RuntimeError"}


def _tiny_budget(amount: str) -> Any:
    from orchestrator.adapters.consumer_registry_memory import (
        SYNTHETIC_CONSUMERS,
        InMemoryConsumerRegistry,
    )

    cards = SYNTHETIC_CONSUMERS[0].model_copy(update={"monthly_budget_brl": Decimal(amount)})
    return InMemoryConsumerRegistry([cards, *SYNTHETIC_CONSUMERS[1:]])


async def test_budget_is_tracked_but_never_changes_the_decision(
    caplog: pytest.LogCaptureFixture,
) -> None:
    baseline = _service()
    service = _service()
    service.consumers = _tiny_budget("0.5000")
    from uuid import uuid4

    first = make_event()
    second = make_event(event_id=uuid4(), idempotency_key="idem-0002")

    with caplog.at_level("WARNING", logger="orchestrator.budget"):
        expected = (await baseline.decide(first)).response
        got = (await service.decide(first)).response
        assert got == expected  # same outcome, factor and costs as with no budget pressure

        costs = await service.costs.for_event(first.event_id)
        total = sum((c.cost_brl for c in costs), Decimal(0))
        assert total > Decimal("0.4")  # the first decision alone crosses 80%
        (entry,) = await service.audit.for_event(first.event_id)
        payload: Any = entry.payload
        assert [a["threshold_pct"] for a in payload["budget"]["alerts"]] == [80]

        await service.decide(second)
    flagged = await service.costs.for_event(second.event_id)
    assert any(c.over_budget for c in flagged)
    assert [a.threshold_pct for a in await service.costs.budget_alerts("2026-12")] == [80, 100]
    messages = [r.getMessage() for r in caplog.records]
    assert len(messages) == 2
    assert "CC-4120 reached 80% of its 2026-12 budget" in messages[0]
    assert verify_chain(await service.audit.read())


async def test_unbudgeted_decision_records_an_empty_budget_section() -> None:
    service = _service()
    event = make_event()
    await service.decide(event)
    (entry,) = await service.audit.for_event(event.event_id)
    payload: Any = entry.payload
    assert payload["budget"] == {"over_budget_cost_event_ids": [], "alerts": []}
