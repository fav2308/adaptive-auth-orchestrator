"""Decisions with app signals (ADR-0052 §2, §3): marker in the audit, no cadence, freshness
inside the idempotent run, billed to ``bank-app``. Everything in memory, SYNTHETIC data."""

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
from orchestrator.adapters.consumer_registry_memory import synthetic_registry
from orchestrator.adapters.cost_ledger_memory import InMemoryCostLedger
from orchestrator.adapters.decision_journal_memory import InMemoryDecisionJournal
from orchestrator.adapters.idempotency_memory import InMemoryIdempotencyStore
from orchestrator.adapters.lake_features import compute_snapshot
from orchestrator.adapters.policy_registry_memory import InMemoryPolicyRegistry
from orchestrator.adapters.price_catalog_memory import synthetic_price_catalog
from orchestrator.adapters.simulators import BureauSimulator, DeviceFingerprintSimulator
from orchestrator.application.decision_service import DecisionService
from orchestrator.application.enrichment import Enricher
from orchestrator.application.lake_export import LakeExporter, decision_row
from orchestrator.domain.app_context import map_context
from orchestrator.domain.app_signals import AppSignals, InvalidAppSignalsError
from orchestrator.domain.decision_trace import build_trace
from orchestrator.domain.events import AuthEvent
from orchestrator.domain.idempotency import IdempotencyConflictError, request_fingerprint
from orchestrator.infra.lake import ParquetLakeSink, open_lake
from tests.factories import FIXED_NOW, make_context, make_event
from tests.unit.domain.test_app_signals import FULL_SECTIONS, GEOHASH, WIFI_HASH, signals


class _Clock:
    def __init__(self) -> None:
        self.now = FIXED_NOW

    def __call__(self) -> datetime:
        return self.now


def _service(clock: _Clock) -> tuple[DecisionService, InMemoryAuditLog, InMemoryCostLedger]:
    prices = synthetic_price_catalog()
    audit, costs = InMemoryAuditLog(), InMemoryCostLedger()
    service = DecisionService(
        consumers=synthetic_registry(),
        enricher=Enricher(
            device=DeviceFingerprintSimulator(),
            bureau=BureauSimulator(),
            prices=prices,
            timeout_ms=100,
            clock=clock,
        ),
        prices=prices,
        journal=InMemoryDecisionJournal(audit, costs),
        idempotency=InMemoryIdempotencyStore(),
        policies=InMemoryPolicyRegistry(),
        clock=clock,
        demo_scenarios=True,
    )
    return service, audit, costs


def _bank_event(**overrides: Any) -> AuthEvent:
    raw = overrides.pop("app_signals", signals())
    mapped = map_context(AppSignals.model_validate(raw), None, None)
    data: dict[str, Any] = {
        "context": make_context(
            consumer_id="bank-app", cost_center="CC-5500", business_unit="digital-bank"
        ),
        "subject_id": "bank-cust-1",
        "device_id": "bank-dev-0123456789abcdef",
        "location": mapped.location,
        "network_id": mapped.network_id,
        "app_signals": mapped.app_signals,
    }
    data.update(overrides)
    return make_event(**data)


async def test_the_audit_keeps_the_marker_and_never_the_cadence() -> None:
    service, audit, costs = _service(_Clock())
    result = await service.decide(_bank_event())
    assert result.response["outcome"] in {"allow", "step_up"}
    (entry,) = await audit.read()
    payload = entry.payload
    assert payload["app_signals"] == {
        "schema_version": "app-signals-v1",
        "source": "device",
        "scenario": None,
        "sections": FULL_SECTIONS,
    }
    event = payload["event"]
    assert isinstance(event, dict)
    assert event["location"] == {"lat": -23.5, "lon": -46.6}
    assert event["network_id"] == f"wifi:{WIFI_HASH}"
    assert "app_signals" not in event
    text = json.dumps(payload)
    for leaked in (GEOHASH, "interval_mean_ms", "interval_stdev_ms", "sample_size", "tap_count"):
        assert leaked not in text
    # Billed to the consumer that triggered it (ADR-0003, ADR-0052 §6); nothing for the signals.
    billed = await costs.for_event(entry.event_id)
    assert billed
    assert {c.context.cost_center for c in billed} == {"CC-5500"}
    assert {c.item for c in billed} == {"device_lookup", "bureau_check"}


async def test_a_scenario_event_is_marked_in_the_audit_the_lake_row_and_the_trace() -> None:
    service, audit, _ = _service(_Clock())
    await service.decide(_bank_event(app_signals=signals(source="scenario", scenario="travel")))
    (entry,) = await audit.read()
    marker = entry.payload["app_signals"]
    assert marker == {
        "schema_version": "app-signals-v1",
        "source": "scenario",
        "scenario": "travel",
        "sections": FULL_SECTIONS,
    }
    assert decision_row(entry)["app_scenario"] == "travel"
    trace = build_trace(entry.payload, entry.timestamp.isoformat(), ())
    assert trace.app_scenario == "travel"
    assert trace.app_signals is not None and trace.app_signals.sections is not None
    assert trace.app_signals.sections.location_permission == "granted"


async def test_a_device_event_has_no_scenario_in_the_lake_row() -> None:
    service, audit, _ = _service(_Clock())
    await service.decide(_bank_event())
    (entry,) = await audit.read()
    assert decision_row(entry)["app_scenario"] is None
    assert build_trace(entry.payload, entry.timestamp.isoformat(), ()).app_scenario is None


async def test_without_app_signals_the_audit_is_unchanged() -> None:
    service, audit, _ = _service(_Clock())
    await service.decide(make_event())
    (entry,) = await audit.read()
    assert "app_signals" not in entry.payload
    assert decision_row(entry)["app_scenario"] is None
    assert build_trace(entry.payload, entry.timestamp.isoformat(), ()).app_scenario is None


async def test_stale_signals_are_refused_before_anything_is_called_or_written() -> None:
    clock = _Clock()
    service, audit, costs = _service(clock)
    clock.now = FIXED_NOW + timedelta(minutes=5, seconds=1)
    event = _bank_event(timestamp=clock.now)  # the event is fresh, the signals are not
    with pytest.raises(InvalidAppSignalsError) as excinfo:
        await service.decide(event)
    assert excinfo.value.code == "INVALID_APP_SIGNALS"
    assert await audit.read() == ()
    assert await costs.for_event(event.event_id) == ()
    # The idempotency reservation was released: the client may retry with fresh signals.
    fresh = signals(collected_at=clock.now.isoformat())
    retried = await service.decide(_bank_event(timestamp=clock.now, app_signals=fresh))
    assert not retried.replayed


async def test_a_retry_replays_even_when_the_signals_are_old_by_then() -> None:
    clock = _Clock()
    service, audit, _ = _service(clock)
    first = await service.decide(_bank_event())
    clock.now = FIXED_NOW + timedelta(hours=1)
    again = await service.decide(_bank_event())
    assert again.replayed
    assert again.response == first.response
    assert len(await audit.read()) == 1


async def test_the_same_key_with_other_signals_is_a_conflict() -> None:
    service, _, _ = _service(_Clock())
    await service.decide(_bank_event())
    other = signals(typing={**signals()["typing"], "interval_mean_ms": 999})
    with pytest.raises(IdempotencyConflictError):
        await service.decide(_bank_event(app_signals=other))


async def test_the_fingerprint_without_app_signals_is_unchanged() -> None:
    """Keys recorded before app signals existed still replay after the upgrade."""
    service, _, _ = _service(_Clock())
    store = service.idempotency
    assert isinstance(store, InMemoryIdempotencyStore)
    event = make_event()
    await service.decide(event)
    expected = request_fingerprint(event.model_dump(mode="json"))
    assert await store.reserve("cards-app", event.idempotency_key, expected) is not None


async def test_the_lake_gets_app_scenario_and_features_skip_scenario_events(
    tmp_path: Path,
) -> None:
    service, audit, costs = _service(_Clock())
    real = _bank_event()
    demo = _bank_event(
        event_id=uuid4(),
        idempotency_key="idem-demo",
        device_id="bank-dev-fedcba9876543210",
        app_signals=signals(source="scenario", scenario="new_device"),
    )
    await service.decide(real)
    await service.decide(demo)
    await LakeExporter(audit=audit, costs=costs, sink=ParquetLakeSink(tmp_path)).export()

    connection = open_lake(tmp_path)
    rows = connection.execute(
        "SELECT device_id, app_scenario FROM decisions ORDER BY audit_sequence"
    ).fetchall()
    assert rows == [(real.device_id, None), (demo.device_id, "new_device")]
    exported = connection.execute("SELECT payload FROM audit_events").fetchall()
    assert all("interval_mean_ms" not in payload for (payload,) in exported)

    snapshot = compute_snapshot(connection, FIXED_NOW + timedelta(hours=1))
    assert [d.device_id for d in snapshot.devices] == [real.device_id]
    (subject,) = snapshot.subjects
    assert subject.events_24h == 1
