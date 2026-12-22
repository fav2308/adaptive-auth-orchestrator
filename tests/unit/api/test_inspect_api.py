from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
from orchestrator.adapters.challenge_store_memory import InMemoryChallengeStore
from orchestrator.adapters.consumer_registry_memory import synthetic_registry
from orchestrator.adapters.cost_ledger_memory import InMemoryCostLedger
from orchestrator.adapters.demo_profiles import DEMO_API_KEYS, SCENARIOS
from orchestrator.application.inspection import InspectionService
from orchestrator.bootstrap import build_runtime
from orchestrator.config import Settings
from orchestrator.main import create_app
from tests.unit.api.test_decisions_api import _auth, _body, _post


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


def test_phase2_sections_are_on_the_page(client: TestClient) -> None:
    html = client.get("/inspect").text
    for marker in ('id="budgets"', 'id="spend"', 'id="outcomes"', 'id="challenges"', "shadow"):
        assert marker in html


def test_budgets_cover_every_cost_center(client: TestClient) -> None:
    from orchestrator.application.clock import utc_now
    from orchestrator.domain.budget import budget_period

    _run(client, SCENARIOS[0].body)  # cards-app login: enrichment costs only
    reports = client.get("/inspect/api/budgets").json()
    assert [r["cost_center"] for r in reports] == [
        "CC-2210",
        "CC-3300",
        "CC-4120",
        "CC-5500",
        "CC-9100",
    ]
    assert {r["period"] for r in reports} == {budget_period(utc_now())}
    cards = reports[2]
    assert cards["business_unit"] == "cards"
    assert cards["budget_brl"] == "50000.0000"
    assert float(cards["spent_brl"]) > 0
    assert {line["category"] for line in cards["lines"]} == {"enrichment"}
    assert reports[0]["lines"] == []
    assert client.get("/inspect/api/budgets?period=2020-01").json()[0]["spent_brl"] == "0.0000"
    assert client.get("/inspect/api/budgets?period=2020-13").status_code == 422


def test_challenges_list_reflects_answers_made_with_demo_values(client: TestClient) -> None:
    by_id = {s.id: s for s in SCENARIOS}
    otp = _run(client, by_id["login-emulator"].body)
    password = _run(client, by_id["login-fraud-flag"].body)
    _run(client, by_id["login-normal"].body)  # allow: no challenge

    demo = client.get("/inspect/api/demo").json()
    auth = {"Authorization": f"Bearer {demo['api_keys']['cards-app']}"}

    def call(cid: str, path: str, body: dict[str, Any]) -> Any:
        headers = {"Idempotency-Key": str(uuid4()), **auth}
        return client.post(f"/v1/challenges/{cid}{path}", json=body, headers=headers)

    assert call(otp["challenge_id"], "/dispatch", {}).status_code == 200
    whatsapp = demo["answers"]["otp_whatsapp"]["correct"]
    body = {"factor": "otp_whatsapp", "answer": whatsapp}
    assert call(otp["challenge_id"], "/attempts", body).json()["final_outcome"] == "allow"
    wrong = demo["answers"]["transactional_password"]["wrong"]
    for _ in range(3):
        call(
            password["challenge_id"],
            "/attempts",
            {"factor": "transactional_password", "answer": wrong},
        )

    views = {c["challenge_id"]: c for c in client.get("/inspect/api/challenges").json()}
    assert len(views) == 2
    passed, failed = views[otp["challenge_id"]], views[password["challenge_id"]]
    assert (passed["status"], passed["final_outcome"], passed["dispatches_sent"]) == (
        "passed",
        "allow",
        1,
    )
    assert [a["kind"] for a in passed["attempts"]] == ["dispatch", "verify"]
    assert (failed["status"], failed["final_outcome"], failed["remaining_attempts"]) == (
        "failed",
        "deny",
        0,
    )
    assert failed["consumer_id"] == "cards-app"
    assert set(demo["answers"]) == {
        "otp_whatsapp",
        "otp_sms",
        "transactional_password",
        "face_biometrics",
    }
    assert demo["answers"]["face_biometrics"] == {
        "correct": "capture-demo-ok",
        "wrong": "capture-demo-spoof",
    }


def test_decision_view_carries_policy_and_shadow() -> None:
    from orchestrator.adapters.policy_registry_memory import (
        InMemoryPolicyRegistry,
        synthetic_policies,
    )
    from orchestrator.domain.policy import POLICY_V1
    from orchestrator.domain.policy_lifecycle import PolicySet

    v2 = next(p for p in synthetic_policies() if p.version == "policy-v2")
    settings = Settings(sim_device_latency_ms=0, sim_bureau_latency_ms=0)
    runtime = build_runtime(
        settings, policies=InMemoryPolicyRegistry(PolicySet(active=POLICY_V1, shadow=v2))
    )
    client = TestClient(create_app(runtime, inspect_enabled=True))
    pix = next(s for s in SCENARIOS if s.id == "pix-low")
    body = {**pix.body, "value_brl": "700.00"}  # high value under v2 (from R$ 500), not under v1
    decision = _run(client, body)
    (view,) = client.get("/inspect/api/decisions").json()
    assert view["policy_version"] == "policy-v1"
    assert view["challenge_id"] == decision["challenge_id"]
    assert (view["shadow_policy_version"], view["shadow_diverges"]) == ("policy-v2", True)
    assert view["shadow_outcome"] == "step_up"
    assert view["shadow_required_assurance"] == "substantial"


def test_agent_runs_and_their_cost_are_inspectable() -> None:
    settings = Settings(sim_device_latency_ms=0, sim_bureau_latency_ms=0, llm_backend="fake")
    client = TestClient(create_app(build_runtime(settings), inspect_enabled=True))
    assert client.get("/inspect/api/agents/runs").json() == []
    empty = client.get("/inspect/api/agents/costs").json()
    assert empty == {"runs": 0, "by_agent": [], "by_cost_center": {}, "total_brl": "0.0000"}
    body = _body(device_id="dev-demo-emulator")
    _post(client, body)
    explained = client.get(f"/v1/decisions/{body['event_id']}/explanation", headers=_auth())
    assert explained.status_code == 200
    (run,) = client.get("/inspect/api/agents/runs").json()
    assert run["agent"] == "decision-explainer" and run["status"] == "completed"
    assert run["run_id"] == explained.json()["run_id"]
    assert run["llm_calls"] == 1 and float(run["cost_brl"]) > 0
    assert client.get("/inspect/api/agents/runs?agent=policy-optimizer").json() == []
    detail = client.get(f"/inspect/api/agents/runs/{run['run_id']}").json()
    assert detail["run"]["run_id"] == run["run_id"]
    assert [p["kind"] for p in detail["proposals"]] == ["explanation"]
    assert client.get(f"/inspect/api/agents/runs/{uuid4()}").status_code == 404
    costs = client.get("/inspect/api/agents/costs").json()
    assert costs["runs"] == 1
    (row,) = costs["by_agent"]
    assert (row["agent"], row["runs"], row["completed"], row["llm_calls"]) == (
        "decision-explainer",
        1,
        1,
        1,
    )
    assert list(costs["by_cost_center"]) == [run["cost_center"]]
    assert costs["total_brl"] == row["cost_brl"] == run["cost_brl"]
    page = client.get("/inspect").text
    assert "Agentes (fora do caminho da decisão)" in page and "loadAgents" in page


async def test_agent_views_are_empty_without_an_agent_store() -> None:
    service = InspectionService(
        audit=InMemoryAuditLog(),
        costs=InMemoryCostLedger(),
        challenges=InMemoryChallengeStore(),
        consumers=synthetic_registry(),
    )
    assert await service.agent_runs() == []
    assert await service.agent_run(uuid4()) is None
    assert (await service.agent_costs()).runs == 0
