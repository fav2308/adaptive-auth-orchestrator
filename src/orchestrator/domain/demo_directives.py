"""Demo scenarios: who may send them, and the simulator directives' guards (ADR-0052 §3). Pure.

``source=scenario`` marks an event as SYNTHETIC: it is excluded from learning and shown as
DEMO. Since the bank forwards the phone's signals, an unguarded marker would let an end user
opt their own events out of learning (QA finding M1 on 5.2a). So the same guards that allow a
directive decide whether a scenario event is accepted at all (``scenarios_allowed``); a
scenario event without them answers ``422 INVALID_APP_SIGNALS``.

A demo scenario event (``app_signals.source = scenario``) may steer the server-side
simulators, so the demo can show the existing signals changing the active decision. Three
guards, all required:

1. ``AAO_DEMO_SCENARIOS=true``, which is refused at startup when ``AAO_ENVIRONMENT`` is
   ``production`` (PM, open question 16: any environment except production);
2. the consumer has ``demo = true`` in the registry (``bank-app``);
3. a directive may only make a signal riskier, never safer (``steer_device``, ``steer_sim``).

Without guards 1 and 2 a scenario event is refused (422), so it is never marked; a scenario
without a server-side part leaves the simulators as they are. Real adapters never read a
directive: applying one is the simulators' job (wired in step 5.3).
"""

from collections.abc import Mapping

from pydantic import BaseModel, Field

from orchestrator.domain.app_signals import AppSignals, DemoScenario, InvalidAppSignalsError
from orchestrator.domain.consumer import Consumer
from orchestrator.domain.primitives import FROZEN
from orchestrator.domain.signals import DeviceSignals
from orchestrator.domain.sim_check import SimSignal

#: ``AAO_ENVIRONMENT`` where directives are never allowed.
PRODUCTION = "production"


class DemoDirectivesForbiddenError(ValueError):
    """``AAO_DEMO_SCENARIOS=true`` with ``AAO_ENVIRONMENT=production``: refuse to start."""


class DemoDirective(BaseModel):
    """What a scenario asks the simulators to report. Each field can only add risk."""

    model_config = FROZEN

    #: The device simulator reports a location mismatch.
    location_mismatch: bool = False
    #: The SIM simulator reports a SIM change this many days ago.
    sim_changed_days_ago: int | None = Field(default=None, ge=0)


#: Server-side part of each scenario (ADR-0052 §3, table). ``new_wifi``, ``pix_burst`` and
#: ``new_device`` change only what the app sends, or are real events: no directive.
SCENARIO_DIRECTIVES: Mapping[DemoScenario, DemoDirective] = {
    DemoScenario.TRAVEL: DemoDirective(location_mismatch=True),
    DemoScenario.SIM_SWAP: DemoDirective(sim_changed_days_ago=1),
}


def check_demo_scenarios(environment: str, enabled: bool) -> None:
    """Guard 1 at startup: raises ``DemoDirectivesForbiddenError`` in production."""
    if enabled and _is_production(environment):
        msg = "AAO_DEMO_SCENARIOS=true is not allowed with AAO_ENVIRONMENT=production"
        raise DemoDirectivesForbiddenError(msg)


def scenarios_allowed(consumer: Consumer, *, enabled: bool, environment: str) -> bool:
    """Guards 1 and 2, shared by scenario acceptance and directives: demo scenarios on,
    not production, and a ``demo`` consumer."""
    return enabled and not _is_production(environment) and consumer.demo


def check_scenario_allowed(
    signals: AppSignals | None, consumer: Consumer, *, enabled: bool, environment: str
) -> None:
    """Refuse a ``source=scenario`` event unless ``scenarios_allowed``.

    Raises ``InvalidAppSignalsError`` (the message names no value).
    """
    if signals is None or not signals.is_scenario:
        return
    if not scenarios_allowed(consumer, enabled=enabled, environment=environment):
        msg = (
            "app_signals.source=scenario is only accepted from a demo consumer with demo "
            "scenarios enabled outside production"
        )
        raise InvalidAppSignalsError(msg)


def directive_for(
    signals: AppSignals | None,
    consumer: Consumer,
    *,
    enabled: bool,
    environment: str,
) -> DemoDirective | None:
    """The directive the simulators may apply to this event, or ``None``.

    ``None`` unless directives are on, outside production, for a ``demo`` consumer, and the
    event is a scenario with a server-side part.
    """
    if (
        not scenarios_allowed(consumer, enabled=enabled, environment=environment)
        or signals is None
        or not signals.is_scenario
        or signals.scenario is None
    ):
        return None
    return SCENARIO_DIRECTIVES.get(signals.scenario)


def steer_device(signals: DeviceSignals, directive: DemoDirective | None) -> DeviceSignals:
    """Guard 3: a location mismatch can be added, never removed."""
    if directive is None or not directive.location_mismatch or signals.location_mismatch:
        return signals
    return signals.model_copy(update={"location_mismatch": True})


def steer_sim(signal: SimSignal | None, directive: DemoDirective | None) -> SimSignal | None:
    """Guard 3: a SIM change can only become more recent. No answer (``None``) stays no
    answer, which already rules OTP out (ADR-0026)."""
    days = directive.sim_changed_days_ago if directive is not None else None
    if signal is None or days is None:
        return signal
    current = signal.days_since_change
    if current is not None and current <= days:
        return signal
    return SimSignal(days_since_change=days)


def _is_production(environment: str) -> bool:
    return environment.strip().lower() == PRODUCTION
