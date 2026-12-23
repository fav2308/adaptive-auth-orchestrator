"""Demo directives reach the simulators (ADR-0052 §3, step 5.3) and the bank's demo profiles.

The guards are tested in ``tests/unit/domain/test_demo_directives.py``; here: a guarded
directive steers the device and SIM simulators, a real adapter never sees it, the audit says
which signals the demo injected, and the bank's devices and customers have pinned profiles.
Everything in memory, SYNTHETIC data.
"""

from datetime import datetime
from typing import Any

import pytest

from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
from orchestrator.adapters.consumer_registry_memory import synthetic_registry
from orchestrator.adapters.cost_ledger_memory import InMemoryCostLedger
from orchestrator.adapters.decision_journal_memory import InMemoryDecisionJournal
from orchestrator.adapters.demo_profiles import (
    BANK_DEVICE_PROFILES,
    BANK_NEW_ACCOUNT_SUBJECT,
    BANK_ONBOARDING_SUBJECTS,
    BANK_SIM_PROFILES,
    DEMO_BUREAU_CHECKED_SUBJECTS,
    DEMO_NO_FACE_SUBJECTS,
    DEMO_SUBJECTS,
)
from orchestrator.adapters.factor_simulators import BiometricsSimulator
from orchestrator.adapters.idempotency_memory import InMemoryIdempotencyStore
from orchestrator.adapters.policy_registry_memory import InMemoryPolicyRegistry
from orchestrator.adapters.price_catalog_memory import synthetic_price_catalog
from orchestrator.adapters.simulators import (
    BureauSimulator,
    DeviceFingerprintSimulator,
    SimSwapSimulator,
)
from orchestrator.application.decision_service import DecisionService
from orchestrator.application.enrichment import Enricher
from orchestrator.domain.demo_directives import DemoDirective
from orchestrator.domain.signals import DeviceSignals
from orchestrator.domain.sim_check import SimSignal
from tests.factories import FIXED_NOW, make_event
from tests.unit.application.test_app_signals_decision import _bank_event
from tests.unit.domain.test_app_signals import signals

BANK_DEVICE = "bank-dev-0123456789abcdef"
TRAVEL = DemoDirective(location_mismatch=True)
SIM_SWAP = DemoDirective(sim_changed_days_ago=1)


def _clock() -> datetime:
    return FIXED_NOW


def _service(*, demo_scenarios: bool = True) -> tuple[DecisionService, InMemoryAuditLog]:
    prices = synthetic_price_catalog()
    audit = InMemoryAuditLog()
    service = DecisionService(
        consumers=synthetic_registry(),
        enricher=Enricher(
            device=DeviceFingerprintSimulator(prefix_profiles=BANK_DEVICE_PROFILES),
            bureau=BureauSimulator(),
            prices=prices,
            timeout_ms=100,
            clock=_clock,
        ),
        prices=prices,
        journal=InMemoryDecisionJournal(audit, InMemoryCostLedger()),
        idempotency=InMemoryIdempotencyStore(),
        policies=InMemoryPolicyRegistry(),
        clock=_clock,
        demo_scenarios=demo_scenarios,
    )
    return service, audit


def _travel() -> dict[str, Any]:
    return signals(source="scenario", scenario="travel")


async def test_travel_steers_the_device_simulator_and_the_audit_says_so() -> None:
    service, audit = _service()
    result = await service.decide(_bank_event(app_signals=_travel()))
    assert "LOCATION_MISMATCH" in result.response["reason_codes"]
    (entry,) = await audit.read()
    assert entry.payload["demo_directive"] == {
        "location_mismatch": True,
        "sim_changed_days_ago": None,
    }


async def test_a_device_event_is_not_steered_and_has_no_directive_section() -> None:
    service, audit = _service()
    result = await service.decide(_bank_event())
    assert "LOCATION_MISMATCH" not in result.response["reason_codes"]
    (entry,) = await audit.read()
    assert "demo_directive" not in entry.payload


async def test_a_scenario_without_a_server_side_part_has_no_directive() -> None:
    service, audit = _service()
    await service.decide(_bank_event(app_signals=signals(source="scenario", scenario="new_wifi")))
    (entry,) = await audit.read()
    assert "demo_directive" not in entry.payload


async def test_without_app_signals_nothing_is_steered() -> None:
    service, audit = _service()
    await service.decide(make_event())
    (entry,) = await audit.read()
    assert "demo_directive" not in entry.payload


class _RealDevice:
    """A non-simulator adapter: it has no ``lookup_steered``, so it never sees a directive."""

    name = "device-sim"  # priced like the simulator; it is not one
    billable_item = "device_lookup"

    def __init__(self) -> None:
        self.calls: list[str] = []

    async def lookup(self, device_id: str) -> DeviceSignals:
        self.calls.append(device_id)
        return DeviceSignals(device_id=device_id, trust_score=0.9, device_age_days=100)


class _RealSim:
    name = "sim-swap-sim"  # priced like the simulator; it is not one
    billable_item = "sim_swap_check"

    async def last_change(self, subject_id: str) -> SimSignal:
        return SimSignal()


def _enricher(device: Any, sim: Any = None) -> Enricher:
    return Enricher(
        device=device,
        bureau=BureauSimulator(),
        prices=synthetic_price_catalog(),
        timeout_ms=100,
        clock=_clock,
        sim=sim,
    )


async def test_a_real_device_adapter_ignores_the_directive() -> None:
    device = _RealDevice()
    result = await _enricher(device).enrich(make_event(device_id=BANK_DEVICE), TRAVEL)
    assert device.calls == [BANK_DEVICE]
    assert result.signals.device is not None
    assert result.signals.device.location_mismatch is False


async def test_a_real_sim_adapter_ignores_the_directive() -> None:
    check = await _enricher(_RealDevice(), _RealSim()).sim_check(make_event(), SIM_SWAP)
    assert check.signal == SimSignal()


async def test_the_sim_simulator_applies_the_sim_swap_directive() -> None:
    sim = SimSwapSimulator(prefix_profiles=BANK_SIM_PROFILES)
    enricher = _enricher(DeviceFingerprintSimulator(), sim)
    event = make_event(subject_id="bank-cust-1")
    assert (await enricher.sim_check(event)).signal == SimSignal()
    steered = await enricher.sim_check(event, SIM_SWAP)
    assert steered.signal == SimSignal(days_since_change=1)
    # Billed like any SIM check: the directive changes the answer, not the cost.
    assert [c.item for c in steered.cost_events] == ["sim_swap_check"]


async def test_the_device_simulator_without_a_directive_is_unchanged() -> None:
    sim = DeviceFingerprintSimulator(prefix_profiles=BANK_DEVICE_PROFILES)
    plain = await _enricher(sim).enrich(make_event(device_id=BANK_DEVICE))
    assert plain.signals.device is not None
    assert plain.signals.device.location_mismatch is False


async def test_bank_devices_get_the_pinned_profile_with_their_own_id() -> None:
    sim = DeviceFingerprintSimulator(prefix_profiles=BANK_DEVICE_PROFILES)
    for device_id in (BANK_DEVICE, "bank-dev-fedcba9876543210"):
        signals_ = await sim.lookup(device_id)
        assert signals_.device_id == device_id
        assert (signals_.trust_score, signals_.device_age_days) == (0.92, 400)
        assert not (signals_.is_emulator or signals_.is_rooted or signals_.location_mismatch)
    other = await sim.lookup("dev-somewhere-else")
    assert other.device_age_days != 400 or other.trust_score != 0.92


async def test_an_exact_override_wins_over_a_prefix_and_the_longest_prefix_wins() -> None:
    pinned = DeviceSignals(device_id="bank-dev-x", trust_score=0.1, device_age_days=1)
    longer = DeviceSignals(device_id="p", trust_score=0.3, device_age_days=3)
    sim = DeviceFingerprintSimulator(
        overrides={"bank-dev-x": pinned},
        prefix_profiles={**BANK_DEVICE_PROFILES, "bank-dev-ff": longer},
    )
    assert await sim.lookup("bank-dev-x") == pinned
    assert (await sim.lookup("bank-dev-ff01")).trust_score == 0.3
    assert (await sim.lookup("bank-dev-0f01")).trust_score == 0.92


async def test_the_steered_device_lookup_only_adds_risk() -> None:
    sim = DeviceFingerprintSimulator(prefix_profiles=BANK_DEVICE_PROFILES)
    assert (await sim.lookup_steered(BANK_DEVICE, TRAVEL)).location_mismatch is True
    assert (await sim.lookup_steered(BANK_DEVICE, SIM_SWAP)).location_mismatch is False


async def test_bank_customers_have_no_recent_sim_change_unless_steered() -> None:
    sim = SimSwapSimulator(prefix_profiles=BANK_SIM_PROFILES)
    for n in range(1, 200):
        assert await sim.last_change(f"bank-cust-{n}") == SimSignal()
    assert await sim.last_change_steered("bank-cust-1", SIM_SWAP) == SimSignal(days_since_change=1)
    # An exact override still wins, and a steered change only gets more recent.
    pinned = SimSwapSimulator(
        overrides={"bank-cust-9": SimSignal(days_since_change=0)},
        prefix_profiles=BANK_SIM_PROFILES,
    )
    assert await pinned.last_change_steered("bank-cust-9", SIM_SWAP) == SimSignal(
        days_since_change=0
    )


@pytest.mark.parametrize("subject", sorted(BANK_ONBOARDING_SUBJECTS)[:3])
async def test_onboarding_customers_have_no_face_until_the_bureau_selfie(subject: str) -> None:
    biometrics = BiometricsSimulator(not_enrolled=DEMO_NO_FACE_SUBJECTS)
    assert (await biometrics.enrollment(subject)).enrolled is False
    await biometrics.enroll(subject, "capture-demo-bureau-ok", bureau_checked_at=FIXED_NOW)
    assert (await biometrics.enrollment(subject)).enrolled is True


def test_the_bank_profiles_cover_numbers_101_to_120_and_a_new_account() -> None:
    assert len(BANK_ONBOARDING_SUBJECTS) == 20
    assert {"bank-cust-101", "bank-cust-120"} <= BANK_ONBOARDING_SUBJECTS
    assert "bank-cust-1" not in DEMO_NO_FACE_SUBJECTS
    assert DEMO_SUBJECTS[BANK_NEW_ACCOUNT_SUBJECT].account_age_days == 10
    assert BANK_NEW_ACCOUNT_SUBJECT in DEMO_BUREAU_CHECKED_SUBJECTS
