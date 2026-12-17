import asyncio
from decimal import Decimal
from itertools import count
from typing import Any
from uuid import UUID

import pytest

from orchestrator.adapters.price_catalog_memory import synthetic_price_catalog
from orchestrator.adapters.simulators import (
    BureauSimulator,
    DeviceFingerprintSimulator,
    SimulatorConfig,
)
from orchestrator.application.enrichment import Enricher
from orchestrator.domain.enums import CostCategory, ProviderStatus
from orchestrator.domain.pricing import UnknownPriceError
from orchestrator.domain.signals import BureauSignals
from tests.factories import EVENT_ID, FIXED_NOW, make_event


def _ids() -> Any:
    counter = count(1)
    return lambda: UUID(int=next(counter))


def _enricher(
    *,
    device_cfg: SimulatorConfig | None = None,
    bureau_cfg: SimulatorConfig | None = None,
    **kw: Any,
) -> Enricher:
    return Enricher(
        device=DeviceFingerprintSimulator(config=device_cfg or SimulatorConfig()),
        bureau=BureauSimulator(config=bureau_cfg or SimulatorConfig()),
        prices=synthetic_price_catalog(),
        timeout_ms=kw.pop("timeout_ms", 50),
        clock=lambda: FIXED_NOW,
        id_factory=_ids(),
        **kw,
    )


async def test_all_providers_ok_gives_full_confidence_and_two_cost_events() -> None:
    result = await _enricher().enrich(make_event())
    assert result.signals.device is not None
    assert result.signals.bureau is not None
    assert result.signals.confidence == 1.0
    assert not result.signals.degraded
    assert [c.item for c in result.cost_events] == ["device_lookup", "bureau_check"]
    assert sum((c.cost_brl for c in result.cost_events), Decimal(0)) == Decimal("0.43")


async def test_cost_events_are_attributed_to_triggering_consumer() -> None:
    event = make_event()
    result = await _enricher().enrich(event)
    for cost in result.cost_events:
        assert cost.context == event.context
        assert cost.triggered_by_event_id == EVENT_ID
        assert cost.category is CostCategory.ENRICHMENT
        assert cost.price_version == "synthetic-2026-12"
        assert cost.timestamp == FIXED_NOW
    assert len({c.cost_event_id for c in result.cost_events}) == 2


async def test_provider_error_degrades_without_billing() -> None:
    result = await _enricher(bureau_cfg=SimulatorConfig(failure_rate=1.0)).enrich(make_event())
    assert result.signals.bureau is None
    assert result.signals.degraded
    assert result.signals.confidence == pytest.approx(0.6)
    statuses = {p.provider: p.status for p in result.signals.providers}
    assert statuses == {"device-sim": ProviderStatus.OK, "bureau-sim": ProviderStatus.ERROR}
    assert [c.item for c in result.cost_events] == ["device_lookup"]


async def test_timeout_degrades_without_billing() -> None:
    enricher = _enricher(device_cfg=SimulatorConfig(latency_ms=200), timeout_ms=20)
    result = await enricher.enrich(make_event())
    assert result.signals.device is None
    assert result.signals.confidence == pytest.approx(0.4)
    statuses = {p.provider: p.status for p in result.signals.providers}
    assert statuses["device-sim"] is ProviderStatus.TIMEOUT
    assert [c.item for c in result.cost_events] == ["bureau_check"]


async def test_all_providers_down_gives_zero_confidence() -> None:
    down = SimulatorConfig(failure_rate=1.0)
    result = await _enricher(device_cfg=down, bureau_cfg=down).enrich(make_event())
    assert result.signals.confidence == 0.0
    assert result.cost_events == ()


async def test_calls_run_in_parallel() -> None:
    slow = SimulatorConfig(latency_ms=40)
    enricher = _enricher(device_cfg=slow, bureau_cfg=slow, timeout_ms=200)
    loop = asyncio.get_running_loop()
    start = loop.time()
    await enricher.enrich(make_event())
    assert loop.time() - start < 0.075


async def test_custom_weights() -> None:
    enricher = _enricher(
        bureau_cfg=SimulatorConfig(failure_rate=1.0),
        confidence_weights={"device": 0.3, "bureau": 0.7},
    )
    assert (await enricher.enrich(make_event())).signals.confidence == pytest.approx(0.3)


async def test_unknown_price_is_an_error_not_a_free_call() -> None:
    enricher = Enricher(
        device=DeviceFingerprintSimulator(name="unpriced-vendor"),
        bureau=BureauSimulator(),
        prices=synthetic_price_catalog(),
        timeout_ms=50,
    )
    with pytest.raises(UnknownPriceError):
        await enricher.enrich(make_event())


async def test_uses_bureau_overrides_by_subject() -> None:
    pinned = BureauSignals(kyc_status="rejected", fraud_flags=2, account_age_days=1)
    enricher = Enricher(
        device=DeviceFingerprintSimulator(),
        bureau=BureauSimulator(overrides={"subj-synthetic-0001": pinned}),
        prices=synthetic_price_catalog(),
        timeout_ms=50,
    )
    assert (await enricher.enrich(make_event())).signals.bureau == pinned


@pytest.mark.parametrize(
    "kwargs",
    [
        {"timeout_ms": 0},
        {"confidence_weights": {"device": 1.0}},
        {"confidence_weights": {"device": 0.5, "bureau": 0.6}},
    ],
)
def test_invalid_configuration(kwargs: dict[str, Any]) -> None:
    base: dict[str, Any] = {
        "device": DeviceFingerprintSimulator(),
        "bureau": BureauSimulator(),
        "prices": synthetic_price_catalog(),
        "timeout_ms": 50,
    }
    base.update(kwargs)
    with pytest.raises(ValueError):
        Enricher(**base)


async def test_each_provider_waits_for_its_own_sla_timeout() -> None:
    """ADR-0030: the device times out at its p99 while the slower bureau still answers."""
    enricher = _enricher(
        device_cfg=SimulatorConfig(latency_ms=60),
        bureau_cfg=SimulatorConfig(latency_ms=60),
        timeout_ms=200,
        device_timeout_ms=20,
        bureau_timeout_ms=200,
    )
    result = await enricher.enrich(make_event())
    statuses = {p.provider: p.status for p in result.signals.providers}
    assert statuses == {"device-sim": ProviderStatus.TIMEOUT, "bureau-sim": ProviderStatus.OK}


def test_per_provider_timeouts_must_be_positive() -> None:
    with pytest.raises(ValueError, match="per-provider timeouts"):
        _enricher(face_timeout_ms=0)
