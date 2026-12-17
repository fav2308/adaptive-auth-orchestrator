"""Carrier SIM check before an OTP (ADR-0026): rule, provider, enrichment and decision."""

import asyncio
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
from orchestrator.adapters.consumer_registry_memory import synthetic_registry
from orchestrator.adapters.cost_ledger_memory import InMemoryCostLedger
from orchestrator.adapters.decision_journal_memory import InMemoryDecisionJournal
from orchestrator.adapters.idempotency_memory import InMemoryIdempotencyStore
from orchestrator.adapters.policy_registry_memory import (
    POLICIES_DIR,
    InMemoryPolicyRegistry,
    load_policy_file,
)
from orchestrator.adapters.price_catalog_memory import synthetic_price_catalog
from orchestrator.adapters.simulators import (
    SIM_RECENT_CHANGE_RATE,
    BureauSimulator,
    DeviceFingerprintSimulator,
    SimSwapSimulator,
    SimulatorConfig,
)
from orchestrator.application.decision_service import DecisionService
from orchestrator.application.enrichment import Enricher
from orchestrator.domain.enums import FactorType, ProviderStatus, UseCase
from orchestrator.domain.factors import FACTOR_CATALOG_V1
from orchestrator.domain.finalize import finalize
from orchestrator.domain.policy import POLICY_V1, evaluate
from orchestrator.domain.policy_lifecycle import PolicySet
from orchestrator.domain.risk import RiskAssessment
from orchestrator.domain.signals import Signals
from orchestrator.domain.sim_check import (
    OTP_FACTORS,
    SimCheckRule,
    SimSignal,
    sim_check_exclusions,
)
from orchestrator.ports.providers import ProviderError
from tests.factories import FIXED_NOW, make_context, make_event

RULE = SimCheckRule(max_days=7)
SUBJECT = "subj-synthetic-0001"
POLICY_V3 = load_policy_file(POLICIES_DIR / "policy-v3.toml")
POLICY_V4 = load_policy_file(POLICIES_DIR / "policy-v4.toml")
#: policy-v3 plus the SIM check only: a profile change still lands on OTP (policy-v4 asks for
#: face there since ADR-0027), so the SIM check can be seen on its own.
SIM_ONLY = POLICY_V3.model_copy(update={"version": "policy-sim-only", "sim_check": RULE})


# -- rule -----------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("signal", "excluded", "reason"),
    [
        (SimSignal(), frozenset(), None),  # no change on record
        (SimSignal(days_since_change=8), frozenset(), None),
        (SimSignal(days_since_change=7), OTP_FACTORS, "SIM_CHANGED_RECENTLY"),
        (SimSignal(days_since_change=0), OTP_FACTORS, "SIM_CHANGED_RECENTLY"),
        (None, OTP_FACTORS, "SIM_CHECK_UNAVAILABLE"),  # no answer: fail safe
    ],
)
def test_exclusions(
    signal: SimSignal | None, excluded: frozenset[FactorType], reason: str | None
) -> None:
    assert sim_check_exclusions(RULE, signal) == (excluded, reason)


def test_otp_factors_and_rule_bounds() -> None:
    assert {FactorType.OTP_SMS, FactorType.OTP_WHATSAPP} == OTP_FACTORS
    with pytest.raises(ValidationError):
        SimCheckRule(max_days=0)
    with pytest.raises(ValidationError):
        SimSignal(days_since_change=-1)


def test_policy_v4_has_the_sim_check_and_v3_does_not() -> None:
    assert POLICY_V4.sim_check == RULE
    assert POLICY_V3.sim_check is None
    changed = {u for u in UseCase if POLICY_V4.use_cases[u] != POLICY_V3.use_cases[u]}
    assert changed == {UseCase.PROFILE_CHANGE}  # face on every profile change (ADR-0027)


# -- simulator ------------------------------------------------------------------------------
async def test_simulator_is_deterministic_with_overrides_and_outages() -> None:
    sim = SimSwapSimulator(
        overrides={"subj-x": SimSignal(days_since_change=1)}, failing_keys=frozenset({"subj-y"})
    )
    assert await sim.last_change("subj-x") == SimSignal(days_since_change=1)
    with pytest.raises(ProviderError):
        await sim.last_change("subj-y")
    answers = [await sim.last_change(f"subj-{i}") for i in range(4000)]
    assert answers == [await sim.last_change(f"subj-{i}") for i in range(4000)]
    recent = [a for a in answers if a.days_since_change is not None]
    assert 0 < len(recent) < 4000 * SIM_RECENT_CHANGE_RATE * 3
    assert all(a.days_since_change is not None and a.days_since_change < 30 for a in recent)


# -- enrichment -----------------------------------------------------------------------------
def _enricher(sim: Any = None, **kw: Any) -> Enricher:
    return Enricher(
        device=DeviceFingerprintSimulator(),
        bureau=BureauSimulator(),
        prices=synthetic_price_catalog(),
        timeout_ms=50,
        clock=lambda: FIXED_NOW,
        sim=sim,
        **kw,
    )


async def test_an_answered_check_is_billed_to_the_triggering_consumer() -> None:
    event = make_event()
    sim = SimSwapSimulator(overrides={SUBJECT: SimSignal(days_since_change=2)})
    result = await _enricher(sim).sim_check(event)
    assert result.signal == SimSignal(days_since_change=2)
    assert result.outcome.status is ProviderStatus.OK
    (cost,) = result.cost_events
    assert (cost.item, cost.provider, cost.cost_brl) == (
        "sim_swap_check",
        "sim-swap-sim",
        Decimal("0.0400"),
    )
    assert cost.context == event.context
    assert cost.triggered_by_event_id == event.event_id


class _SlowSim:
    name = "slow-sim"
    billable_item = "sim_swap_check"

    async def last_change(self, subject_id: str) -> SimSignal:
        await asyncio.sleep(1)
        return SimSignal()


async def test_no_answer_is_none_and_not_billed() -> None:
    failing = SimSwapSimulator(failing_keys=frozenset({SUBJECT}))
    for sim, status in ((failing, ProviderStatus.ERROR), (_SlowSim(), ProviderStatus.TIMEOUT)):
        result = await _enricher(sim, sim_timeout_ms=10).sim_check(make_event())
        assert (result.signal, result.outcome.status, result.cost_events) == (None, status, ())
    unconfigured = await _enricher().sim_check(make_event())
    assert (unconfigured.signal, unconfigured.cost_events) == (None, ())


def test_sim_timeout_must_be_positive() -> None:
    with pytest.raises(ValueError, match="sim_timeout_ms"):
        _enricher(sim_timeout_ms=0)


# -- decision -------------------------------------------------------------------------------
class _Service(DecisionService):
    @property
    def audit(self) -> InMemoryAuditLog:
        assert isinstance(self.journal, InMemoryDecisionJournal)
        return self.journal.audit

    @property
    def costs(self) -> InMemoryCostLedger:
        assert isinstance(self.journal, InMemoryDecisionJournal)
        return self.journal.costs


def _service(sim: Any, policy: Any = SIM_ONLY) -> _Service:
    prices = synthetic_price_catalog()
    return _Service(
        consumers=synthetic_registry(),
        enricher=Enricher(
            device=DeviceFingerprintSimulator(config=SimulatorConfig()),
            bureau=BureauSimulator(config=SimulatorConfig()),
            prices=prices,
            timeout_ms=100,
            clock=lambda: FIXED_NOW,
            sim=sim,
        ),
        prices=prices,
        journal=InMemoryDecisionJournal(InMemoryAuditLog(), InMemoryCostLedger()),
        idempotency=InMemoryIdempotencyStore(),
        policies=InMemoryPolicyRegistry(PolicySet(active=policy)),
        clock=lambda: FIXED_NOW,
    )


def _profile_change() -> Any:
    """The profile-change floor asks for SUBSTANTIAL: the cheapest factor is WhatsApp OTP."""
    context = make_context(
        consumer_id="registry-app",
        cost_center="CC-2210",
        business_unit="registry",
        use_case=UseCase.PROFILE_CHANGE,
    )
    return make_event(use_case=UseCase.PROFILE_CHANGE, context=context)


async def _audit(service: _Service, event: Any) -> Any:
    (entry,) = await service.audit.for_event(event.event_id)
    return entry.payload


async def test_a_recent_sim_change_rules_otp_out() -> None:
    service = _service(SimSwapSimulator(overrides={SUBJECT: SimSignal(days_since_change=1)}))
    event = _profile_change()
    result = await service.decide(event)
    assert result.response["outcome"] == "step_up"
    assert result.response["selected_factor"] == "face_biometrics"
    assert result.response["required_assurance"] == "substantial"
    assert result.response["reason_codes"][-1] == "SIM_CHANGED_RECENTLY"
    # Device and bureau, plus the SIM check, all billed to the consumer that asked.
    assert result.response["enrichment_cost_brl"] == "0.4700"
    items = sorted(c.item for c in await service.costs.for_event(event.event_id))
    assert items == ["bureau_check", "device_lookup", "sim_swap_check"]
    payload = await _audit(service, event)
    assert payload["sim_check"] == {
        "provider": "sim-swap-sim",
        "status": "ok",
        "latency_ms": payload["sim_check"]["latency_ms"],
        "days_since_change": 1,
        "max_days": 7,
        "excluded_factors": ["otp_sms", "otp_whatsapp"],
    }
    assert payload["decision"]["selected_factor"] == "face_biometrics"
    assert len(payload["cost_event_ids"]) == 3


async def test_no_recent_change_keeps_the_otp() -> None:
    service = _service(SimSwapSimulator(overrides={SUBJECT: SimSignal(days_since_change=40)}))
    event = _profile_change()
    result = await service.decide(event)
    assert result.response["selected_factor"] == "otp_whatsapp"
    assert "SIM_CHANGED_RECENTLY" not in result.response["reason_codes"]
    payload = await _audit(service, event)
    assert payload["sim_check"]["excluded_factors"] == []


async def test_no_answer_from_the_carrier_fails_safe_without_billing() -> None:
    service = _service(SimSwapSimulator(failing_keys=frozenset({SUBJECT})))
    event = _profile_change()
    result = await service.decide(event)
    assert result.response["selected_factor"] == "face_biometrics"
    assert result.response["reason_codes"][-1] == "SIM_CHECK_UNAVAILABLE"
    assert result.response["enrichment_cost_brl"] == "0.4300"
    assert (await _audit(service, event))["sim_check"]["status"] == "error"


async def test_no_check_without_an_otp_or_without_the_rule() -> None:
    swapped = SimSwapSimulator(overrides={SUBJECT: SimSignal(days_since_change=0)})
    # A low-risk login asks for no factor at all.
    service = _service(swapped)
    login = make_event()
    assert (await service.decide(login)).response["outcome"] == "allow"
    assert (await _audit(service, login))["sim_check"] is None
    # policy-v1 has no SIM check: the OTP stays, nothing is asked or billed.
    service = _service(swapped, POLICY_V1)
    event = _profile_change()
    result = await service.decide(event)
    assert result.response["selected_factor"] == "otp_whatsapp"
    assert result.response["enrichment_cost_brl"] == "0.4300"
    assert (await _audit(service, event))["sim_check"] is None


def test_finalize_never_fails_open_when_the_exclusion_leaves_no_factor() -> None:
    """With OTP ruled out and biometrics unavailable, the fail-safe outcome applies."""
    event = _profile_change()
    assessment = RiskAssessment(
        score=0,
        confidence=1.0,
        reason_codes=(),
        signals_snapshot=Signals(confidence=1.0),
        scorer_version="rules-v1",
    )
    result = evaluate(event, assessment, SIM_ONLY)
    catalog = tuple(s for s in FACTOR_CATALOG_V1 if s.factor is not FactorType.FACE_BIOMETRICS)
    costs = {s.factor: Decimal("0.10") for s in catalog}
    decision, choice = finalize(
        event,
        assessment,
        result,
        catalog,
        costs,
        excluded=OTP_FACTORS,
        extra_reasons=("SIM_CHANGED_RECENTLY",),
    )
    assert choice is None
    assert decision.outcome.value == "deny"
    assert decision.reason_codes[-2:] == ("SIM_CHANGED_RECENTLY", "NO_ELIGIBLE_FACTOR")
