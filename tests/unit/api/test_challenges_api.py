from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from orchestrator.adapters.factor_simulators import DEMO_OTP_CODE
from orchestrator.bootstrap import build_runtime
from orchestrator.config import Settings
from orchestrator.main import create_app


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
    response = client.post("/v1/decisions", json=body, headers={"Idempotency-Key": str(uuid4())})
    assert response.status_code == 200
    decision: dict[str, Any] = response.json()
    assert decision["outcome"] == "step_up"
    assert decision["selected_factor"] == "otp_whatsapp"
    assert decision["challenge_id"]
    return decision


def _post(client: TestClient, path: str, body: dict[str, Any], key: str | None = None) -> Any:
    return client.post(path, json=body, headers={"Idempotency-Key": key or str(uuid4())})


def test_full_otp_flow(client: TestClient) -> None:
    cid = _step_up(client)["challenge_id"]
    base = f"/v1/challenges/{cid}"

    view = client.get(base, params={"consumer_id": "cards-app"})
    assert view.status_code == 200
    assert view.json()["status"] == "pending"
    assert view.json()["last_attempt"] is None

    sent = _post(client, f"{base}/dispatch", {"consumer_id": "cards-app"}, key="d1")
    assert sent.status_code == 200
    assert sent.headers["Idempotent-Replayed"] == "false"
    assert sent.json()["attempt_cost_brl"] == "0.0500"

    replay = _post(client, f"{base}/dispatch", {"consumer_id": "cards-app"}, key="d1")
    assert replay.headers["Idempotent-Replayed"] == "true"

    body = {"consumer_id": "cards-app", "factor": "otp_whatsapp", "answer": DEMO_OTP_CODE}
    done = _post(client, f"{base}/attempts", body)
    assert done.status_code == 200
    assert done.json()["status"] == "passed"
    assert done.json()["final_outcome"] == "allow"


def test_other_consumer_and_unknown_challenge_are_404(client: TestClient) -> None:
    cid = _step_up(client)["challenge_id"]
    other = client.get(f"/v1/challenges/{cid}", params={"consumer_id": "pix-app"})
    assert other.status_code == 404
    assert other.json()["error"] == "CHALLENGE_NOT_FOUND"
    unknown = client.get(f"/v1/challenges/{uuid4()}", params={"consumer_id": "cards-app"})
    assert unknown.status_code == 404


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
    response = client.post(f"/v1/challenges/{cid}/dispatch", json={"consumer_id": "cards-app"})
    assert response.status_code == 422
