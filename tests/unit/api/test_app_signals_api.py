"""``POST /v1/decisions`` with ``app_signals`` end to end, in memory (ADR-0052 §2).

The 422s never echo a submitted value. SYNTHETIC data only.
"""

import asyncio
import json
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from orchestrator.adapters.demo_profiles import DEMO_API_KEYS, DEMO_OPERATOR_KEYS
from orchestrator.application.lake_export import decision_row
from orchestrator.bootstrap import Runtime, build_runtime
from orchestrator.config import Settings
from orchestrator.main import create_app
from tests.factories import FIXED_NOW
from tests.unit.domain.test_app_signals import FULL_SECTIONS, GEOHASH, WIFI_HASH, signals

#: SYNTHETIC values that must never come back in an error body.
SECRET_LIKE = ("MyHomeWiFi-synthetic", "-23.55123", "4242")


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
        "subject_id": "bank-cust-1",
        "device_id": "bank-dev-0123456789abcdef",
        "timestamp": FIXED_NOW.isoformat(),
        "app_signals": signals(),
    }
    body.update(overrides)
    return body


def _post(client: TestClient, body: dict[str, Any], key: str | None = None) -> Any:
    headers = {
        "Idempotency-Key": key or str(uuid4()),
        "Authorization": f"Bearer {DEMO_API_KEYS['bank-app']}",
    }
    return client.post("/v1/decisions", json=body, headers=headers)


def _entry(runtime: Runtime, event_id: str) -> Any:
    (entry,) = asyncio.run(runtime.inspection.audit.for_event(UUID(event_id)))
    return entry


def test_bank_app_login_with_app_signals(client: TestClient, runtime: Runtime) -> None:
    body = _body()
    response = _post(client, body)
    assert response.status_code == 200, response.text
    assert response.json()["policy_version"] == "policy-v1"
    entry = _entry(runtime, body["event_id"])
    assert entry.payload["event"]["location"] == {"lat": -23.5, "lon": -46.6}
    assert entry.payload["event"]["network_id"] == f"wifi:{WIFI_HASH}"
    assert entry.payload["app_signals"]["source"] == "device"
    text = json.dumps(entry.payload)
    assert GEOHASH not in text
    assert "interval_mean_ms" not in text
    row = decision_row(entry)
    assert (row["network_id"], row["geo_lat"], row["geo_lon"]) == (
        f"wifi:{WIFI_HASH}",
        -23.5,
        -46.6,
    )
    assert row["app_scenario"] is None


@pytest.mark.parametrize(
    ("use_case", "extra"),
    [("pix", {"value_brl": "50.00"}), ("credit_request", {}), ("profile_change", {})],
)
def test_bank_app_may_call_every_use_case(
    client: TestClient, use_case: str, extra: dict[str, Any]
) -> None:
    assert _post(client, _body(use_case=use_case, **extra)).status_code == 200


def test_scenario_event_is_marked(client: TestClient, runtime: Runtime) -> None:
    body = _body(app_signals=signals(source="scenario", scenario="new_wifi"))
    assert _post(client, body).status_code == 200
    entry = _entry(runtime, body["event_id"])
    assert entry.payload["app_signals"] == {
        "schema_version": "app-signals-v1",
        "source": "scenario",
        "scenario": "new_wifi",
        "sections": FULL_SECTIONS,
    }
    assert decision_row(entry)["app_scenario"] == "new_wifi"


def test_the_audit_marker_records_the_sections_sent(client: TestClient, runtime: Runtime) -> None:
    sparse = signals(geo={"geohash": None, "permission": "denied"}, typing=None, touch=None)
    del sparse["device"]
    body = _body(app_signals=sparse)
    assert _post(client, body).status_code == 200
    assert _entry(runtime, body["event_id"]).payload["app_signals"]["sections"] == {
        "device": None,
        "location": "present",
        "network": "present",
        "typing": None,
        "touch": None,
        "location_permission": "denied",
        "network_kind": "wifi",
    }


def test_a_minimal_payload_and_null_sections_are_accepted(client: TestClient) -> None:
    minimal = {
        "schema_version": "app-signals-v1",
        "source": "device",
        "collected_at": FIXED_NOW.isoformat(),
        "geo": None,
        "network": {"kind": "wifi", "wifi_hash": None},
    }
    assert _post(client, _body(app_signals=minimal)).status_code == 200


def test_requests_without_app_signals_are_unchanged(client: TestClient, runtime: Runtime) -> None:
    body = _body()
    del body["app_signals"]
    assert _post(client, body).status_code == 200
    assert "app_signals" not in _entry(runtime, body["event_id"]).payload


def _assert_no_echo(response: Any) -> None:
    for value in (*SECRET_LIKE, GEOHASH, WIFI_HASH):
        assert value not in response.text


@pytest.mark.parametrize(
    ("app_signals", "loc"),
    [
        ({**signals(), "lat": -23.55123}, ["body", "app_signals", "<unknown>"]),
        (
            {**signals(), "network": {"kind": "wifi", "ssid": "MyHomeWiFi-synthetic"}},
            ["body", "app_signals", "network", "<unknown>"],
        ),
        (
            {**signals(), "typing": {**signals()["typing"], "keys": "4242"}},
            ["body", "app_signals", "typing", "<unknown>"],
        ),
        (
            {**signals(), "geo": {"geohash": "MyHomeWiFi-synthetic", "permission": "granted"}},
            ["body", "app_signals", "geo", "geohash"],
        ),
        (
            {**signals(), "network": {"kind": "cellular", "wifi_hash": "4242"}},
            ["body", "app_signals", "network", "wifi_hash"],
        ),
        (
            {**signals(), "typing": {**signals()["typing"], "sample_size": 4242}},
            ["body", "app_signals", "typing", "sample_size"],
        ),
        ({**signals(), "source": "scenario"}, ["body", "app_signals"]),
    ],
    ids=["raw-lat", "ssid", "keys", "bad-geohash", "hash-off-wifi", "range", "no-scenario"],
)
def test_invalid_signals_are_422_without_echo(
    client: TestClient, app_signals: dict[str, Any], loc: list[str]
) -> None:
    response = _post(client, _body(app_signals=app_signals))
    assert response.status_code == 422
    data = response.json()
    assert data["error"] == "INVALID_APP_SIGNALS"
    assert data["message"] == "app_signals do not match app-signals-v1"
    assert loc in [e["loc"] for e in data["detail"]]
    for error in data["detail"]:
        assert set(error) <= {"type", "loc", "msg"}
    _assert_no_echo(response)


def test_other_errors_keep_the_usual_422_shape(client: TestClient) -> None:
    response = _post(client, _body(cost_center=None))
    assert response.status_code == 422
    assert "error" not in response.json()
    assert response.json()["detail"][0]["loc"] == ["body", "cost_center"]


def test_errors_in_signals_and_elsewhere_still_answer_invalid_app_signals(
    client: TestClient,
) -> None:
    body = _body(cost_center=None, app_signals={**signals(), "lat": -23.55123})
    response = _post(client, body)
    assert response.status_code == 422
    assert response.json()["error"] == "INVALID_APP_SIGNALS"
    assert {tuple(e["loc"]) for e in response.json()["detail"]} >= {
        ("body", "cost_center"),
        ("body", "app_signals", "<unknown>"),
    }
    _assert_no_echo(response)


def test_stale_signals_are_422(client: TestClient) -> None:
    stale = signals(collected_at=(FIXED_NOW - timedelta(minutes=6)).isoformat())
    response = _post(client, _body(app_signals=stale))
    assert response.status_code == 422
    assert response.json() == {
        "error": "INVALID_APP_SIGNALS",
        "message": "app_signals.collected_at is more than 5 minutes before the event timestamp",
    }


def test_future_signals_are_422(client: TestClient) -> None:
    future = signals(collected_at=(FIXED_NOW + timedelta(minutes=1)).isoformat())
    response = _post(client, _body(app_signals=future))
    assert response.status_code == 422
    assert response.json()["error"] == "INVALID_APP_SIGNALS"


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        (
            {"location": {"lat": -23.55123, "lon": -46.6}},
            "send location or app_signals.geo.geohash, not both",
        ),
        (
            {"network_id": "MyHomeWiFi-synthetic"},
            "send network_id or app_signals.network.wifi_hash, not both",
        ),
    ],
)
def test_conflicting_context_is_422(
    client: TestClient, runtime: Runtime, overrides: dict[str, Any], message: str
) -> None:
    body = _body(**overrides)
    response = _post(client, body)
    assert response.status_code == 422
    assert response.json() == {"error": "CONFLICTING_CONTEXT", "message": message}
    _assert_no_echo(response)
    assert asyncio.run(runtime.inspection.audit.for_event(UUID(body["event_id"]))) == ()


def test_direct_context_is_fine_when_the_signals_do_not_carry_it(client: TestClient) -> None:
    app_signals = signals(geo={"permission": "denied"}, network={"kind": "cellular"})
    body = _body(
        app_signals=app_signals,
        location={"lat": -23.55, "lon": -46.63},
        network_id="carrier-synthetic",
    )
    assert _post(client, body).status_code == 200


def test_a_retry_replays_and_other_signals_conflict(client: TestClient) -> None:
    body = _body()
    first = _post(client, body, key="bank-idem-1")
    again = _post(client, body, key="bank-idem-1")
    assert again.json() == first.json()
    assert again.headers["Idempotent-Replayed"] == "true"
    other = {**body, "app_signals": signals(touch=None)}
    clash = _post(client, other, key="bank-idem-1")
    assert clash.status_code == 422
    assert clash.json()["error"] == "IDEMPOTENCY_KEY_REUSED"


def test_the_openapi_documents_app_signals(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    request = schema["components"]["schemas"]["DecisionRequest"]
    assert "app_signals" in request["properties"]
    assert "AppSignals" in schema["components"]["schemas"]


# -- operator API (ADR-0052, step 5.8) --------------------------------------------------------
def test_operator_api_shows_the_origin_and_never_a_signal_value() -> None:
    """The decisions list and trace carry the marker and audited facts, never a raw signal."""
    runtime = build_runtime(
        Settings(
            sim_device_latency_ms=0,
            sim_bureau_latency_ms=0,
            demo_scenarios=True,
            shadow_scoring=True,
        )
    )
    runtime.decisions.clock = lambda: FIXED_NOW
    client = TestClient(create_app(runtime))
    device, scenario, plain = _body(), _body(), _body()
    scenario["app_signals"] = signals(source="scenario", scenario="travel")
    del plain["app_signals"]
    for body in (device, scenario, plain):
        assert _post(client, body).status_code == 200
    asyncio.run(runtime.decisions.settle())
    operator = {"Authorization": f"Bearer {DEMO_OPERATOR_KEYS['analyst-demo'][1]}"}

    def ids(origin: str) -> list[str]:
        page = client.get(f"/ops/decisions?origin={origin}", headers=operator)
        assert page.status_code == 200
        return [i["event_id"] for i in page.json()["items"]]

    assert ids("app") == [device["event_id"]]
    assert ids("scenario") == [scenario["event_id"]]
    assert ids("other") == [plain["event_id"]]
    assert client.get("/ops/decisions?origin=bank", headers=operator).status_code == 422
    listed = client.get("/ops/decisions", headers=operator)
    rows = {i["event_id"]: i for i in listed.json()["items"]}
    assert (
        rows[scenario["event_id"]]["app_source"],
        rows[scenario["event_id"]]["app_scenario"],
    ) == (
        "scenario",
        "travel",
    )
    assert rows[device["event_id"]]["app_source"] == "device"
    assert rows[plain["event_id"]]["app_source"] is None

    trace = client.get(f"/ops/decisions/{scenario['event_id']}/trace", headers=operator)
    assert trace.status_code == 200
    app = trace.json()["app_signals"]
    assert (app["source"], app["scenario"], trace.json()["app_scenario"]) == (
        "scenario",
        "travel",
        "travel",
    )
    assert app["location_recorded"] and app["wifi_network_recorded"]
    assert app["shadow"]["scorer_version"] == "rules-v4"
    assert app["shadow"]["typing_measured"] and app["shadow"]["sample_size"] == 8
    assert (
        client.get(f"/ops/decisions/{plain['event_id']}/trace", headers=operator).json()[
            "app_signals"
        ]
        is None
    )
    for response in (listed, trace):
        for leaked in (GEOHASH, WIFI_HASH, "wifi:", "-23.5", "-46.6", "cadence_z", "interval_"):
            assert leaked not in response.text, leaked
