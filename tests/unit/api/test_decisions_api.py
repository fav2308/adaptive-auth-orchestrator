import statistics
import time
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from orchestrator.bootstrap import build_decision_service
from orchestrator.config import Settings
from orchestrator.main import create_app


@pytest.fixture
def client() -> TestClient:
    settings = Settings(sim_device_latency_ms=0, sim_bureau_latency_ms=0)
    return TestClient(create_app(build_decision_service(settings)))


def _body(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "event_id": str(uuid4()),
        "consumer_id": "cards-app",
        "cost_center": "CC-4120",
        "business_unit": "cards",
        "use_case": "login",
        "channel": "app",
        "subject_id": "subj-synthetic-0001",
        "device_id": "dev-synthetic-0001",
        "timestamp": "2026-12-15T12:00:00Z",
    }
    body.update(overrides)
    return body


def _post(client: TestClient, body: dict[str, Any], key: str = "idem-1") -> Any:
    return client.post("/v1/decisions", json=body, headers={"Idempotency-Key": key})


def test_decision_happy_path(client: TestClient) -> None:
    response = _post(client, _body())
    assert response.status_code == 200
    data = response.json()
    assert data["outcome"] == "allow"
    assert data["policy_version"] == "policy-v1"
    assert data["enrichment_cost_brl"] == "0.4300"
    assert response.headers["Idempotent-Replayed"] == "false"


def test_replay_returns_same_response(client: TestClient) -> None:
    body = _body()
    first = _post(client, body)
    second = _post(client, body)
    assert second.status_code == 200
    assert second.json() == first.json()
    assert second.headers["Idempotent-Replayed"] == "true"


def test_key_reuse_with_different_body_is_422(client: TestClient) -> None:
    _post(client, _body())
    response = _post(client, _body())
    assert response.status_code == 422
    assert response.json()["error"] == "IDEMPOTENCY_KEY_REUSED"


@pytest.mark.parametrize(
    ("overrides", "code"),
    [
        ({"consumer_id": "ghost"}, "UNKNOWN_CONSUMER"),
        ({"cost_center": "CC-9999"}, "COST_CENTER_MISMATCH"),
        ({"use_case": "pix", "value_brl": "10.00"}, "USE_CASE_NOT_ALLOWED"),
    ],
)
def test_consumer_rejections_are_403(
    client: TestClient, overrides: dict[str, Any], code: str
) -> None:
    response = _post(client, _body(**overrides))
    assert response.status_code == 403
    assert response.json()["error"] == code


@pytest.mark.parametrize(
    "body",
    [
        _body(consumer_id=None),
        _body(value_brl=10.5),
        _body(timestamp="2026-12-15T12:00:00"),
        _body(cpf="000.000.000-00"),
    ],
    ids=["missing-consumer", "float-money", "naive-timestamp", "unknown-field"],
)
def test_invalid_bodies_are_422(client: TestClient, body: dict[str, Any]) -> None:
    assert _post(client, body).status_code == 422


def test_pix_without_value_is_422(client: TestClient) -> None:
    body = _body(consumer_id="pix-app", cost_center="CC-3300", business_unit="payments")
    response = _post(client, {**body, "use_case": "pix"})
    assert response.status_code == 422
    assert "value_brl is required" in response.text


def test_pix_with_string_value_is_accepted(client: TestClient) -> None:
    body = _body(
        consumer_id="pix-app",
        cost_center="CC-3300",
        business_unit="payments",
        use_case="pix",
        value_brl="150.00",
    )
    response = _post(client, body)
    assert response.status_code == 200
    assert response.json()["outcome"] == "step_up"


def test_missing_idempotency_key_is_422(client: TestClient) -> None:
    assert client.post("/v1/decisions", json=_body()).status_code == 422


def test_p95_latency_within_budget_with_simulated_providers() -> None:
    settings = Settings()  # default simulator latencies (20 ms device, 40 ms bureau)
    client = TestClient(create_app(build_decision_service(settings)))
    timings: list[float] = []
    for i in range(40):
        start = time.perf_counter()
        assert _post(client, _body(), key=f"k-{i}").status_code == 200
        timings.append((time.perf_counter() - start) * 1000)
    p95 = statistics.quantiles(timings, n=20)[-1]
    assert p95 < settings.decision_timeout_ms
