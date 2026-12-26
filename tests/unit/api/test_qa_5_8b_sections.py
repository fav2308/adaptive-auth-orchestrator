"""QA of step 5.8b (ADR-0052): the audit marker's ``sections`` under edge payloads.

- the marker never holds a value (nulls, permission without geohash, every enum state);
- payloads the contract refuses (extra keys, unknown kinds, a client-sent ``sections``) never
  reach the audit;
- a retry with the same idempotency key replays and writes no second marker;
- the trace drops odd states from a row and never passes free text on;
- the decision itself is the same with sparse or full sections.

SYNTHETIC data only.
"""

import asyncio
import json
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from orchestrator.adapters.demo_profiles import DEMO_OPERATOR_KEYS
from orchestrator.bootstrap import Runtime
from orchestrator.domain.app_signals import (
    MARKER_SECTIONS,
    GeoPermission,
    NetworkKind,
    audit_marker,
)
from orchestrator.domain.decision_trace import _app_sections
from tests.unit.api.test_app_signals_api import _body, _entry, _post, client, runtime
from tests.unit.domain.test_app_signals import GEOHASH, WIFI_HASH, parse, signals

__all__ = ["client", "runtime"]  # pytest fixtures, re-used

_ENUM_STATES = {None, "present"} | {p.value for p in GeoPermission} | {k.value for k in NetworkKind}


def _trace(client: TestClient, event_id: str) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {DEMO_OPERATOR_KEYS['analyst-demo'][1]}"}
    response = client.get(f"/ops/decisions/{event_id}/trace", headers=headers)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


# --- the marker never holds a value ---------------------------------------------------------


@pytest.mark.parametrize("permission", ["granted", "denied", "unavailable"])
def test_permission_without_geohash_is_present_with_its_permission(permission: str) -> None:
    sections = audit_marker(parse(signals(geo={"permission": permission})))["sections"]
    assert isinstance(sections, dict)
    assert sections["location"] == "present"
    assert sections["location_permission"] == permission


def test_wifi_without_hash_and_ios_without_root_hold_no_value() -> None:
    payload = signals(
        network={"kind": "wifi", "wifi_hash": None},
        device={"platform": "ios", "os_major": 17, "physical": None, "app_version": "2.3.4"},
    )
    marker = audit_marker(parse(payload))
    sections = marker["sections"]
    assert isinstance(sections, dict)
    assert set(sections) == {*MARKER_SECTIONS, "location_permission", "network_kind"}
    assert set(sections.values()) <= _ENUM_STATES
    text = json.dumps(marker)
    for leaked in ("ios", "17", "2.3.4", GEOHASH, WIFI_HASH):
        assert leaked not in text, leaked


@pytest.mark.parametrize(
    "app_signals",
    [
        signals(network={"kind": "5g"}),
        signals(network={"kind": "cellular", "wifi_hash": WIFI_HASH}),
        signals(geo={"geohash": GEOHASH, "permission": "denied"}),
        signals(geo={"permission": "granted", "lat": -23.55}),
        signals(network={"kind": "wifi", "ssid": "MyHomeWiFi-synthetic"}),
        {**signals(), "sections": {"device": "present"}},
        {**signals(), "typing": {**signals()["typing"], "keys": "4242"}},
    ],
    ids=[
        "unknown-kind",
        "hash-off-wifi",
        "geohash-denied",
        "geo-lat",
        "ssid",
        "client-sent-sections",
        "keystrokes",
    ],
)
def test_refused_payloads_never_reach_the_audit(
    client: TestClient, runtime: Runtime, app_signals: dict[str, Any]
) -> None:
    body = _body(app_signals=app_signals)
    response = _post(client, body)
    assert response.status_code == 422, response.text
    assert response.json()["error"] == "INVALID_APP_SIGNALS"
    for leaked in ("MyHomeWiFi-synthetic", "-23.55", "4242", "5g"):
        assert leaked not in response.text, leaked
    assert asyncio.run(runtime.inspection.audit.for_event(UUID(body["event_id"]))) == ()


def test_a_retry_with_the_same_key_replays_one_marker(client: TestClient, runtime: Runtime) -> None:
    body = _body(app_signals=signals(touch=None, device=None))
    key = str(uuid4())
    first = _post(client, body, key=key)
    second = _post(client, body, key=key)
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    entry = _entry(runtime, body["event_id"])  # exactly one audit entry for the event
    assert entry.payload["app_signals"]["sections"]["touch"] is None
    assert entry.payload["app_signals"]["sections"]["device"] is None


# --- the trace reads a row safely -----------------------------------------------------------


@pytest.mark.parametrize("value", [None, [], "present", 1, True, ["present"]])
def test_a_non_mapping_sections_reads_as_not_recorded(value: Any) -> None:
    assert _app_sections(value) is None


@pytest.mark.parametrize(
    "odd",
    [
        "PRESENT",
        "yes",
        1,
        True,
        "present ",
        pytest.param(
            {"v": "present"},
            marks=pytest.mark.xfail(
                raises=TypeError,
                strict=True,
                reason="QA 5.8b: an unhashable permission/kind crashes the trace (500)",
            ),
        ),
        pytest.param(
            ["granted"],
            marks=pytest.mark.xfail(
                raises=TypeError,
                strict=True,
                reason="QA 5.8b: an unhashable permission/kind crashes the trace (500)",
            ),
        ),
        GEOHASH,
        WIFI_HASH,
    ],
)
def test_odd_states_are_dropped_and_never_passed_on(odd: Any) -> None:
    trace = _app_sections(
        {
            **dict.fromkeys(MARKER_SECTIONS, odd),
            "location_permission": odd,
            "network_kind": odd,
        }
    )
    assert trace is not None
    dumped = trace.model_dump(mode="json")
    assert {dumped[name] for name in MARKER_SECTIONS} == {"absent"}
    assert dumped["location_permission"] is None
    assert dumped["network_kind"] is None
    for leaked in (GEOHASH, WIFI_HASH, "yes", "PRESENT"):
        assert leaked not in trace.model_dump_json()


def test_null_maps_to_absent_and_extra_row_keys_are_dropped() -> None:
    trace = _app_sections(
        {
            "device": None,
            "location": "present",
            "location_permission": "granted",
            "geohash": GEOHASH,  # a key that should never be there is not passed on
            "wifi_hash": WIFI_HASH,
        }
    )
    assert trace is not None
    assert trace.model_dump(mode="json") == {
        "device": "absent",
        "location": "present",
        "network": "absent",
        "typing": "absent",
        "touch": "absent",
        "location_permission": "granted",
        "network_kind": None,
    }


def test_the_trace_of_an_all_null_payload_is_all_absent(client: TestClient) -> None:
    body = _body(app_signals=signals(device=None, geo=None, network=None, typing=None, touch=None))
    assert _post(client, body).status_code == 200
    assert _trace(client, body["event_id"])["app_signals"]["sections"] == {
        **dict.fromkeys(MARKER_SECTIONS, "absent"),
        "location_permission": None,
        "network_kind": None,
    }


# --- decision behavior unchanged ------------------------------------------------------------


def test_touch_and_device_presence_does_not_change_the_decision(
    client: TestClient, runtime: Runtime
) -> None:
    """The marker is audit-only: the same event with or without the sections no rule reads
    (touch) decides the same and scores the same."""
    full, sparse = _body(), _body(app_signals=signals(touch=None))
    a, b = _post(client, full).json(), _post(client, sparse).json()
    for key in ("outcome", "score", "reason_codes", "selected_factor", "required_assurance"):
        assert a[key] == b[key], key
    ea, eb = _entry(runtime, full["event_id"]), _entry(runtime, sparse["event_id"])
    assert ea.payload["assessment"] == eb.payload["assessment"]
