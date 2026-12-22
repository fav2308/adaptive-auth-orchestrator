"""Demo scenarios: acceptance guard and simulator directives (ADR-0052 §3, QA finding M1)."""

from typing import Any

import pytest

from orchestrator.domain.app_signals import AppSignals, InvalidAppSignalsError
from orchestrator.domain.consumer import Consumer
from orchestrator.domain.demo_directives import (
    DemoDirective,
    DemoDirectivesForbiddenError,
    check_demo_scenarios,
    check_scenario_allowed,
    directive_for,
    scenarios_allowed,
    steer_device,
    steer_sim,
)
from orchestrator.domain.enums import UseCase
from orchestrator.domain.signals import DeviceSignals
from orchestrator.domain.sim_check import SimSignal
from tests.unit.domain.test_app_signals import signals


def _consumer(*, demo: bool = True) -> Consumer:
    return Consumer(
        consumer_id="bank-app",
        cost_center="CC-5500",
        business_unit="digital-bank",
        allowed_use_cases=frozenset({UseCase.LOGIN}),
        monthly_budget_brl="2000.00",
        demo=demo,
    )


def _scenario(name: str = "travel") -> AppSignals:
    return AppSignals.model_validate(signals(source="scenario", scenario=name))


ON: dict[str, Any] = {"enabled": True, "environment": "local"}


@pytest.mark.parametrize("environment", ["production", "PRODUCTION", " production "])
def test_demo_scenarios_refuse_to_start_in_production(environment: str) -> None:
    with pytest.raises(DemoDirectivesForbiddenError, match="production"):
        check_demo_scenarios(environment, enabled=True)
    check_demo_scenarios(environment, enabled=False)
    check_demo_scenarios("staging", enabled=True)


@pytest.mark.parametrize(
    ("demo", "enabled", "environment", "allowed"),
    [
        (True, True, "local", True),
        (True, True, "staging", True),
        (False, True, "local", False),  # not a demo consumer
        (True, False, "local", False),  # AAO_DEMO_SCENARIOS off
        (True, True, "production", False),  # production
    ],
)
def test_each_guard_is_required(demo: bool, enabled: bool, environment: str, allowed: bool) -> None:
    consumer = _consumer(demo=demo)
    assert scenarios_allowed(consumer, enabled=enabled, environment=environment) is allowed
    kw = {"enabled": enabled, "environment": environment}
    if allowed:
        check_scenario_allowed(_scenario(), consumer, **kw)
        assert directive_for(_scenario(), consumer, **kw) == DemoDirective(location_mismatch=True)
    else:
        with pytest.raises(InvalidAppSignalsError) as refused:
            check_scenario_allowed(_scenario(), consumer, **kw)
        assert refused.value.code == "INVALID_APP_SIGNALS"
        assert "travel" not in str(refused.value)
        assert directive_for(_scenario(), consumer, **kw) is None


def test_device_signals_and_no_signals_are_always_accepted() -> None:
    for consumer in (_consumer(demo=False), _consumer()):
        check_scenario_allowed(None, consumer, enabled=False, environment="production")
        device = AppSignals.model_validate(signals())
        check_scenario_allowed(device, consumer, enabled=False, environment="production")
        assert directive_for(device, consumer, **ON) is None
        assert directive_for(None, consumer, **ON) is None


def test_scenarios_without_a_server_side_part_have_no_directive() -> None:
    assert directive_for(_scenario("travel"), _consumer(), **ON) == DemoDirective(
        location_mismatch=True
    )
    assert directive_for(_scenario("sim_swap"), _consumer(), **ON) == DemoDirective(
        sim_changed_days_ago=1
    )
    for name in ("new_wifi", "pix_burst", "new_device"):
        assert directive_for(_scenario(name), _consumer(), **ON) is None


def _device(*, mismatch: bool) -> DeviceSignals:
    return DeviceSignals(
        device_id="bank-dev-0123456789abcdef",
        trust_score=0.9,
        device_age_days=100,
        location_mismatch=mismatch,
    )


def test_a_directive_can_only_add_a_location_mismatch() -> None:
    travel = DemoDirective(location_mismatch=True)
    assert steer_device(_device(mismatch=False), travel).location_mismatch is True
    assert steer_device(_device(mismatch=True), travel).location_mismatch is True
    # No directive, or one without the mismatch, never clears it.
    for directive in (None, DemoDirective()):
        assert steer_device(_device(mismatch=True), directive).location_mismatch is True
        assert steer_device(_device(mismatch=False), directive).location_mismatch is False


@pytest.mark.parametrize(
    ("current", "expected"),
    [(None, 1), (30, 1), (1, 1), (0, 0)],
)
def test_a_sim_change_can_only_become_more_recent(current: int | None, expected: int) -> None:
    swap = DemoDirective(sim_changed_days_ago=1)
    assert steer_sim(SimSignal(days_since_change=current), swap) == SimSignal(
        days_since_change=expected
    )


def test_no_carrier_answer_stays_no_answer_and_no_directive_changes_nothing() -> None:
    swap = DemoDirective(sim_changed_days_ago=1)
    assert steer_sim(None, swap) is None
    signal = SimSignal(days_since_change=40)
    assert steer_sim(signal, None) is signal
    assert steer_sim(signal, DemoDirective(location_mismatch=True)) is signal
