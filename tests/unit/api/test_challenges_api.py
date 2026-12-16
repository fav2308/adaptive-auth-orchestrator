from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from orchestrator.adapters.demo_profiles import DEMO_API_KEYS
from orchestrator.adapters.factor_simulators import DEMO_OTP_CODE
from orchestrator.bootstrap import build_runtime
from orchestrator.config import Settings
from orchestrator.main import create_app

AUTH = {"Authorization": f"Bearer {DEMO_API_KEYS['cards-app']}"}


@pytest.fixture
def client() -> TestClient:
    settings = Settings(sim_device_latency_ms=0, sim_bureau_latency_ms=0)
    return TestClient(create_app(build_runtime(settings)))


def _step_up(client: TestClient) -> dict[str, Any]:
    """Emulator device: score 60, SUBSTANTIAL step-up with WhatsApp OTP."""
    body = {
        "event_id": str(uuid4()),
        "consumer_id": "cards-app",
        "cost_center": "CC-4120",
        "business_unit": "cards",
        "use_case": "login",
        "channel": "app",
        "subject_id": "subj-synthetic-0001",
        "device_id": "dev-demo-emulator",
        "timestamp": "2026-12-15T12:00:00Z",
    }
    headers = {"Idempotency-Key": str(uuid4()), **AUTH}
    response = client.post("/v1/decisions", json=body, headers=headers)
    assert response.status_code == 200
    decision: dict[str, Any] = response.json()
    assert decision["outcome"] == "step_up"
    assert decision["selected_factor"] == "otp_whatsapp"
    assert decision["challenge_id"]
    return decision


def _post(
    client: TestClient, path: str, body: dict[str, Any] | None, key: str | None = None
) -> Any:
    headers = {"Idempotency-Key": key or str(uuid4()), **AUTH}
    return client.post(path, json=body, headers=headers)


def test_full_otp_flow(client: TestClient) -> None:
    cid = _step_up(client)["challenge_id"]
    base = f"/v1/challenges/{cid}"

    view = client.get(base, headers=AUTH)
    assert view.status_code == 200
    assert view.json()["status"] == "pending"
    assert view.json()["last_attempt"] is None

    sent = _post(client, f"{base}/dispatch", None, key="d1")
    assert sent.status_code == 200
    assert sent.headers["Idempotent-Replayed"] == "false"
    assert sent.json()["attempt_cost_brl"] == "0.0500"

    replay = _post(client, f"{base}/dispatch", {"consumer_id": "cards-app"}, key="d1")
    assert replay.headers["Idempotent-Replayed"] == "true"

    body = {"factor": "otp_whatsapp", "answer": DEMO_OTP_CODE}
    done = _post(client, f"{base}/attempts", body)
    assert done.status_code == 200
    assert done.json()["status"] == "passed"
    assert done.json()["final_outcome"] == "allow"


def test_other_consumer_and_unknown_challenge_are_404(client: TestClient) -> None:
    cid = _step_up(client)["challenge_id"]
    pix = {"Authorization": f"Bearer {DEMO_API_KEYS['pix-app']}"}
    other = client.get(f"/v1/challenges/{cid}", headers=pix)
    assert other.status_code == 404
    assert other.json()["error"] == "CHALLENGE_NOT_FOUND"
    unknown = client.get(f"/v1/challenges/{uuid4()}", headers=AUTH)
    assert unknown.status_code == 404


def test_declared_consumer_must_match_the_key(client: TestClient) -> None:
    cid = _step_up(client)["challenge_id"]
    get = client.get(f"/v1/challenges/{cid}", params={"consumer_id": "pix-app"}, headers=AUTH)
    assert get.status_code == 403
    assert get.json()["error"] == "CONSUMER_MISMATCH"
    ok = _post(client, f"/v1/challenges/{cid}/dispatch", {"consumer_id": "cards-app"})
    assert ok.status_code == 200


def test_challenge_endpoints_require_a_key(client: TestClient) -> None:
    cid = _step_up(client)["challenge_id"]
    assert client.get(f"/v1/challenges/{cid}").status_code == 401
    response = client.post(f"/v1/challenges/{cid}/dispatch", headers={"Idempotency-Key": "x"})
    assert response.status_code == 401


@pytest.mark.parametrize(
    ("answer_body", "status", "code"),
    [
        ({"factor": "otp_whatsapp"}, 409, "CHALLENGE_NOT_DISPATCHED"),
        ({"factor": "otp_sms"}, 422, "CHALLENGE_WRONG_FACTOR"),
    ],
)
def test_state_errors_map_to_http(
    client: TestClient, answer_body: dict[str, Any], status: int, code: str
) -> None:
    cid = _step_up(client)["challenge_id"]
    body = {"consumer_id": "cards-app", "answer": "x", **answer_body}
    response = _post(client, f"/v1/challenges/{cid}/attempts", body)
    assert response.status_code == status
    assert response.json()["error"] == code


@pytest.mark.parametrize(
    "body",
    [
        {"consumer_id": "cards-app", "factor": "otp_whatsapp", "answer": ""},
        {"consumer_id": "cards-app", "factor": "carrier_pigeon", "answer": "1"},
        {"consumer_id": "cards-app", "factor": "otp_whatsapp", "answer": "1", "extra": 1},
    ],
)
def test_invalid_attempt_bodies_are_422(client: TestClient, body: dict[str, Any]) -> None:
    cid = _step_up(client)["challenge_id"]
    assert _post(client, f"/v1/challenges/{cid}/attempts", body).status_code == 422


def test_idempotency_key_is_required(client: TestClient) -> None:
    cid = _step_up(client)["challenge_id"]
    response = client.post(f"/v1/challenges/{cid}/dispatch", headers=AUTH)
    assert response.status_code == 422


def test_showback_json_and_csv_are_scoped_to_the_key(client: TestClient) -> None:
    from orchestrator.application.clock import utc_now
    from orchestrator.domain.budget import budget_period

    cid = _step_up(client)["challenge_id"]
    _post(client, f"/v1/challenges/{cid}/dispatch", None)  # factor cost (OTP sent)
    pix = {"Authorization": f"Bearer {DEMO_API_KEYS['pix-app']}"}
    pix_body = {
        "event_id": str(uuid4()),
        "cost_center": "CC-3300",
        "business_unit": "payments",
        "use_case": "pix",
        "channel": "app",
        "subject_id": "subj-synthetic-0001",
        "device_id": "dev-synthetic-0001",
        "value_brl": "10.00",
        "timestamp": "2026-12-15T12:00:00Z",
    }
    headers = {"Idempotency-Key": str(uuid4()), **pix}
    assert client.post("/v1/decisions", json=pix_body, headers=headers).status_code == 200

    period = budget_period(utc_now())
    report = client.get("/v1/showback", headers=AUTH).json()
    assert report["period"] == period
    assert report["cost_center"] == "CC-4120"
    assert {line["consumer_id"] for line in report["lines"]} == {"cards-app"}
    assert {line["category"] for line in report["lines"]} == {"enrichment", "factor"}
    assert report["budget_brl"] == "50000.0000"
    assert report["alerts"] == []
    total = sum(float(line["total_brl"]) for line in report["lines"])
    assert float(report["spent_brl"]) == pytest.approx(total)

    pix_report = client.get(f"/v1/showback?period={period}", headers=pix).json()
    assert pix_report["cost_center"] == "CC-3300"
    assert {line["consumer_id"] for line in pix_report["lines"]} == {"pix-app"}

    response = client.get("/v1/showback?format=csv", headers=AUTH)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert f'filename="showback-CC-4120-{period}.csv"' in response.headers["content-disposition"]
    header, *rows = response.text.strip().split("\n")
    assert header.startswith("period,cost_center,business_unit,consumer_id,use_case")
    assert len(rows) == len(report["lines"])
    assert all(row.startswith(f"{period},CC-4120,cards,cards-app,login,") for row in rows)


def test_showback_requires_a_key_and_a_valid_period(client: TestClient) -> None:
    assert client.get("/v1/showback").status_code == 401
    assert client.get("/v1/showback?period=2026-13", headers=AUTH).status_code == 422
    assert client.get("/v1/showback?format=xml", headers=AUTH).status_code == 422
    empty = client.get("/v1/showback?period=2020-01", headers=AUTH).json()
    assert (empty["lines"], empty["spent_brl"], empty["consumed_pct"]) == ([], "0.0000", "0.00")
