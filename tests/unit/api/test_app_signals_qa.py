"""QA of ``app-signals-v1`` (ADR-0052, step 5.2a): privacy and abuse edge cases.

The two echo bugs QA found are fixed; their tests stay as regressions. SYNTHETIC data only.
"""

import asyncio
import json
import logging
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from orchestrator.adapters.demo_profiles import DEMO_API_KEYS
from orchestrator.bootstrap import Runtime, build_runtime
from orchestrator.config import Settings
from orchestrator.main import create_app
from tests.factories import FIXED_NOW
from tests.unit.domain.test_app_signals import GEOHASH, WIFI_HASH, signals

#: Values that are only in the raw app signals (the cadence means are distinctive numbers).
RAW_VALUES = (GEOHASH, WIFI_HASH, '"interval_mean_ms"', '"interval_stdev_ms"')


@pytest.fixture
def runtime() -> Runtime:
    built = build_runtime(
        Settings(sim_device_latency_ms=0, sim_bureau_latency_ms=0, demo_scenarios=True)
    )
    built.decisions.clock = lambda: FIXED_NOW
    return built


@pytest.fixture
def client(runtime: Runtime) -> TestClient:
    return TestClient(create_app(runtime))


def _body(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "event_id": str(uuid4()),
        "cost_center": "CC-5500",
        "business_unit": "digital-bank",
        "use_case": "login",
        "channel": "app",
        "subject_id": "bank-cust-2",
        "device_id": "bank-dev-fedcba9876543210",
        "timestamp": FIXED_NOW.isoformat(),
        "app_signals": signals(),
    }
    body.update(overrides)
    return body


def _post(client: TestClient, body: Any, key: str | None = None) -> Any:
    headers = {
        "Idempotency-Key": key or str(uuid4()),
        "Authorization": f"Bearer {DEMO_API_KEYS['bank-app']}",
    }
    return client.post("/v1/decisions", json=body, headers=headers)


def _assert_no_raw_signal(text: str) -> None:
    for value in RAW_VALUES:
        assert value not in text, value


def test_a_missing_top_level_field_does_not_echo_the_signals(client: TestClient) -> None:
    body = _body()
    del body["subject_id"]
    response = _post(client, body)
    assert response.status_code == 422
    _assert_no_raw_signal(response.text)


def test_a_body_that_is_not_an_object_does_not_echo_the_signals(client: TestClient) -> None:
    response = _post(client, [_body()])
    assert response.status_code == 422
    _assert_no_raw_signal(response.text)


def test_a_wrong_top_level_value_does_not_echo_the_signals(client: TestClient) -> None:
    response = _post(client, _body(value_brl="not-money"))
    assert response.status_code == 422
    _assert_no_raw_signal(response.text)


def test_stale_signals_release_the_key_so_a_fresh_retry_is_decided(client: TestClient) -> None:
    body = _body(app_signals=signals(collected_at=(FIXED_NOW - timedelta(minutes=6)).isoformat()))
    assert _post(client, body, key="qa-fresh-1").status_code == 422
    fresh = {**body, "app_signals": signals()}
    response = _post(client, fresh, key="qa-fresh-1")
    assert response.status_code == 200, response.text
    assert response.headers.get("Idempotent-Replayed") != "true"


def test_freshness_cannot_be_bypassed_by_moving_the_event_timestamp(client: TestClient) -> None:
    old = FIXED_NOW - timedelta(minutes=10)
    body = _body(timestamp=old.isoformat(), app_signals=signals(collected_at=old.isoformat()))
    response = _post(client, body)
    assert response.status_code == 422
    assert response.json()["message"].endswith("before the server clock")


def test_an_explicit_null_location_is_not_a_conflict(client: TestClient) -> None:
    assert _post(client, _body(location=None, network_id=None)).status_code == 200


def test_the_same_key_with_another_cell_conflicts(client: TestClient) -> None:
    body = _body()
    assert _post(client, body, key="qa-cell-1").status_code == 200
    far = signals(geo={"geohash": "7h2wj", "permission": "granted"})
    clash = _post(client, {**body, "app_signals": far}, key="qa-cell-1")
    assert clash.json()["error"] == "IDEMPOTENCY_KEY_REUSED"


def test_the_same_key_with_another_geohash_in_the_same_cell_replays(client: TestClient) -> None:
    """Documents the trade-off: the geohash is dropped before the fingerprint, so a geohash
    in the same 0.1 degree cell (6gyf4 and 6gyf5 both map to -23.5, -46.6) is the same
    request. Nothing kept differs, so the replay is safe."""
    body = _body()
    first = _post(client, body, key="qa-cell-2")
    same_cell = signals(geo={"geohash": "6gyf5", "permission": "granted"})
    again = _post(client, {**body, "app_signals": same_cell}, key="qa-cell-2")
    assert again.json() == first.json()
    assert again.headers["Idempotent-Replayed"] == "true"


def test_the_idempotency_store_and_logs_never_hold_raw_signals(
    client: TestClient, runtime: Runtime, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    body = _body()
    assert _post(client, body, key="qa-store-1").status_code == 200
    stored = repr(vars(runtime.decisions.idempotency))
    _assert_no_raw_signal(stored)
    _assert_no_raw_signal(caplog.text)
    (entry,) = asyncio.run(runtime.inspection.audit.for_event(UUID(body["event_id"])))
    # By design the Wi-Fi hash is kept once, as the event's network_id (ADR-0052 §2).
    audit = json.dumps(entry.payload).replace(f'"network_id": "wifi:{WIFI_HASH}"', "")
    _assert_no_raw_signal(audit)


def test_a_scenario_event_keeps_the_active_decision_of_the_same_request(
    client: TestClient,
) -> None:
    """The marker never changes the active decision (ADR-0052 §5, floor unchanged): a
    scenario without a server-side part decides exactly like the device event, and one with
    a directive (5.3) changes only the signal its directive names."""
    device = _post(client, _body(event_id=str(uuid4()))).json()
    scenario = _post(
        client,
        _body(event_id=str(uuid4()), app_signals=signals(source="scenario", scenario="new_wifi")),
    ).json()
    keep = ("outcome", "required_assurance", "selected_factor", "score", "reason_codes")
    assert {k: scenario[k] for k in keep} == {k: device[k] for k in keep}
    travel = _post(
        client,
        _body(event_id=str(uuid4()), app_signals=signals(source="scenario", scenario="travel")),
    ).json()
    assert set(travel["reason_codes"]) - set(device["reason_codes"]) <= {"LOCATION_MISMATCH"}
    assert travel["score"] >= device["score"]


def test_an_unknown_key_name_inside_app_signals_is_not_echoed(client: TestClient) -> None:
    body = _body()
    body["app_signals"]["network"]["MyHomeWiFi-synthetic"] = "x"
    response = _post(client, body)
    assert response.status_code == 422
    assert "MyHomeWiFi-synthetic" not in response.text
    assert response.json()["detail"][0]["loc"][-1] == "<unknown>"


def test_a_missing_top_level_field_does_not_echo_the_cpf(client: TestClient) -> None:
    body = _body(customer_document="10005543339")
    del body["subject_id"]
    response = _post(client, body)
    assert response.status_code == 422
    assert "10005543339" not in response.text
