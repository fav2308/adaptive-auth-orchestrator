"""Scorer v2 in shadow (ADR-0016): audit only, never changes the decision."""

import asyncio
from typing import Any

import pytest

from orchestrator.adapters.feature_store_memory import InMemoryFeatureStore
from orchestrator.application import decision_service
from orchestrator.application.inspection import _view
from orchestrator.application.lake_export import decision_row
from orchestrator.domain.audit import verify_chain
from orchestrator.domain.features import (
    DeviceFeatures,
    FeatureSnapshot,
    SubjectFeatures,
)
from orchestrator.domain.scoring_v2 import RULES_V4
from tests.factories import make_event
from tests.unit.application.test_decision_service import _Service, _service
from tests.unit.domain.test_features import AS_OF, device, subject

EVENT = make_event()


def _farm_store() -> InMemoryFeatureStore:
    store = InMemoryFeatureStore()
    snapshot = FeatureSnapshot(
        as_of=AS_OF,
        subjects=(
            subject(
                subject_id=EVENT.subject_id,
                events_24h=12,
                events_7d=12,
                events_30d=12,
                distinct_devices_30d=5,
                new_devices_7d=3,
            ),
        ),
        devices=(device(device_id=EVENT.device_id, distinct_subjects_30d=8),),
    )
    asyncio.run(store.load(snapshot))
    return store


async def _payload(service: _Service) -> Any:
    (entry,) = await service.audit.for_event(EVENT.event_id)
    return entry.payload


async def test_without_feature_store_nothing_is_recorded() -> None:
    service = _service()
    await service.decide(EVENT)
    assert (await _payload(service))["shadow_score"] is None


def test_v2_goes_to_audit_only_and_records_what_it_read() -> None:
    async def run() -> None:
        baseline = _service()
        service = _service(feature_store=store)
        base = await baseline.decide(EVENT)
        result = await service.decide(EVENT)
        # Same response, bill and (no) challenge as without v2.
        assert result.response == base.response
        assert result.response["outcome"] == "allow"
        assert len(await service.costs.for_event(EVENT.event_id)) == len(
            await baseline.costs.for_event(EVENT.event_id)
        )

        payload = await _payload(service)
        v2 = payload["shadow_score"]
        assert v2["scorer_version"] == "rules-v4"
        assert v2["feature_set_version"] == "features-v2"
        assert v2["features_available"] is True
        assert v2["subject_features"]["new_devices_7d"] == 3
        assert v2["device_features"]["distinct_subjects_30d"] == 8
        assert set(v2["reason_codes"]) >= {
            "VELOCITY_24H",
            "MANY_DEVICES_30D",
            "NEW_DEVICES_7D",
            "DEVICE_SHARED_30D",
        }
        assert v2["score"] > payload["assessment"]["score"]
        assert v2["policy_version"] == "policy-v1"
        assert v2["outcome"] != "allow"
        assert v2["diverges"] is True
        assert verify_chain(await service.audit.read())

        (entry,) = await service.audit.for_event(EVENT.event_id)
        row = decision_row(entry)
        assert row["shadow_scorer_version"] == "rules-v4"
        assert row["shadow_score"] == v2["score"]
        assert row["shadow_score_diverges"] is True
        assert row["shadow_features_available"] is True
        assert row["shadow_score_reason_codes"] == v2["reason_codes"]
        view = _view(entry)
        assert view.shadow_score == v2["score"]
        assert view.shadow_score_outcome == v2["outcome"]
        assert view.shadow_score_reason_codes == v2["reason_codes"]

    store = _farm_store()
    asyncio.run(run())


async def test_unknown_subject_and_device_are_not_safe() -> None:
    service = _service(feature_store=InMemoryFeatureStore())
    await service.decide(EVENT)
    v2 = (await _payload(service))["shadow_score"]
    assert v2["features_available"] is True
    assert v2["subject_features"] is None
    assert {"SUBJECT_NO_HISTORY", "DEVICE_NO_HISTORY"} <= set(v2["reason_codes"])


class _BrokenStore:
    async def subject(self, subject_id: str) -> SubjectFeatures | None:
        msg = "redis down"
        raise ConnectionError(msg)

    async def device(self, device_id: str) -> DeviceFeatures | None:
        return None


class _SlowStore:
    def __init__(self) -> None:
        self.cancelled = False

    async def subject(self, subject_id: str) -> SubjectFeatures | None:
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            self.cancelled = True
            raise
        return None

    async def device(self, device_id: str) -> DeviceFeatures | None:
        return None


@pytest.mark.parametrize("store", [_BrokenStore(), _SlowStore()], ids=["error", "timeout"])
async def test_store_failure_is_unknown_and_never_fails_the_decision(store: Any) -> None:
    service = _service(feature_store=store, feature_timeout_ms=5)
    result = await service.decide(EVENT)
    assert result.response["outcome"] == "allow"
    v2 = (await _payload(service))["shadow_score"]
    assert v2["features_available"] is False
    assert "FEATURES_UNAVAILABLE" in v2["reason_codes"]


async def test_scorer_error_is_recorded_and_the_decision_stands(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(*args: Any, **kw: Any) -> Any:
        msg = "boom"
        raise ValueError(msg)

    monkeypatch.setattr(decision_service, "score_with_app", broken)
    service = _service(feature_store=InMemoryFeatureStore())
    result = await service.decide(EVENT)
    assert result.response["outcome"] == "allow"
    assert (await _payload(service))["shadow_score"] == {
        "scorer_version": RULES_V4.version,
        "error": "ValueError",
    }


async def test_feature_read_is_cancelled_when_enrichment_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _SlowStore()
    service = _service(feature_store=store, feature_timeout_ms=5_000)

    async def failing(event: Any, directive: Any = None) -> Any:
        await asyncio.sleep(0.01)  # the feature read is in flight
        msg = "enrichment bug"
        raise RuntimeError(msg)

    monkeypatch.setattr(service.enricher, "enrich", failing)
    with pytest.raises(RuntimeError, match="enrichment bug"):
        await service.decide(EVENT)
    for _ in range(5):
        await asyncio.sleep(0)
    assert store.cancelled
