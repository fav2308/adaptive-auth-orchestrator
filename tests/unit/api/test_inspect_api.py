from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from orchestrator.adapters.demo_profiles import DEMO_API_KEYS, SCENARIOS
from orchestrator.bootstrap import build_runtime
from orchestrator.config import Settings
from orchestrator.main import create_app


@pytest.fixture
def client() -> TestClient:
    settings = Settings(sim_device_latency_ms=0, sim_bureau_latency_ms=0)
    return TestClient(create_app(build_runtime(settings), inspect_enabled=True))


def _run(client: TestClient, body: dict[str, Any]) -> dict[str, Any]:
    event_id = str(uuid4())
    response = client.post(
        "/v1/decisions",
        json={**body, "event_id": event_id, "timestamp": "2026-12-15T12:00:00Z"},
        headers={
            "Idempotency-Key": f"k-{event_id}",
            "Authorization": f"Bearer {DEMO_API_KEYS[body['consumer_id']]}",
        },
    )
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    return data


def test_page_is_served(client: TestClient) -> None:
    response = client.get("/inspect")
    assert response.status_code == 200
    assert "Inspeção do motor de decisão" in response.text
    assert "innerHTML" not in response.text  # data is rendered with textContent only


def test_empty_state(client: TestClient) -> None:
    assert client.get("/inspect/api/decisions").json() == []
    assert client.get("/inspect/api/costs").json() == {
        "rows": [],
        "total_brl": "0.0000",
        "events": 0,
    }
    assert client.get("/inspect/api/audit/verify").json() == {"valid": True, "entries": 0}


@pytest.mark.parametrize("scenario", SCENARIOS, ids=[s.id for s in SCENARIOS])
def test_every_scenario_produces_its_documented_outcome(client: TestClient, scenario: Any) -> None:
    data = _run(client, scenario.body)
    expected = scenario.expectation.split()[0]
    assert data["outcome"] == expected, (scenario.id, data)


def test_scenario_factors_match_expectations(client: TestClient) -> None:
    by_id = {s.id: s for s in SCENARIOS}
    expected = {
        "login-fraud-flag": "transactional_password",
        "login-emulator": "otp_whatsapp",
        "login-bureau-offline": "otp_whatsapp",
        "pix-low": "transactional_password",
        "pix-high": "otp_whatsapp",
        "profile-change": "otp_whatsapp",
    }
    for sid, factor in expected.items():
        assert _run(client, by_id[sid].body)["selected_factor"] == factor, sid


def test_views_after_decisions(client: TestClient) -> None:
    by_id = {s.id: s for s in SCENARIOS}
    first = _run(client, by_id["login-normal"].body)
    _run(client, by_id["pix-high"].body)
    _run(client, by_id["pix-high-device-offline"].body)

    decisions = client.get("/inspect/api/decisions").json()
    assert [d["sequence"] for d in decisions] == [3, 2, 1]  # most recent first
    latest = decisions[0]
    assert latest["outcome"] == "deny"
    assert latest["cost_center"] == "CC-3300"
    assert "DEGRADED_SIGNALS" in latest["reason_codes"]
    assert decisions[1]["estimated_total_cost_brl"] == "0.4826"

    detail = client.get(f"/inspect/api/decisions/{first['event_id']}").json()
    assert detail[0]["payload"]["decision"]["outcome"] == "allow"

    report = client.get("/inspect/api/costs").json()
    rows = {(r["cost_center"], r["item"]): r for r in report["rows"]}
    assert rows[("CC-4120", "device_lookup")]["events"] == 1
    assert rows[("CC-3300", "device_lookup")]["events"] == 1  # offline device is not billed
    assert rows[("CC-3300", "bureau_check")]["events"] == 2
    assert report["events"] == 5
    assert report["total_brl"] == "1.2100"

    assert client.get("/inspect/api/audit/verify").json() == {"valid": True, "entries": 3}


def test_unknown_event_detail_is_404(client: TestClient) -> None:
    assert client.get(f"/inspect/api/decisions/{uuid4()}").status_code == 404


def test_scenarios_endpoint(client: TestClient) -> None:
    listed = client.get("/inspect/api/scenarios").json()
    assert [s["id"] for s in listed] == [s.id for s in SCENARIOS]
    assert all("event_id" not in s["body"] for s in listed)


def test_scenarios_carry_the_demo_key_of_their_consumer(client: TestClient) -> None:
    for scenario in client.get("/inspect/api/scenarios").json():
        assert scenario["api_key"] == DEMO_API_KEYS[scenario["body"]["consumer_id"]]
