import asyncio
import statistics
import time
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from orchestrator.adapters.demo_profiles import DEMO_API_KEYS
from orchestrator.application.lake_export import decision_row
from orchestrator.bootstrap import build_runtime
from orchestrator.config import Settings
from orchestrator.main import create_app


@pytest.fixture
def client() -> TestClient:
    settings = Settings(sim_device_latency_ms=0, sim_bureau_latency_ms=0)
    return TestClient(create_app(build_runtime(settings)))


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


def _auth(consumer: str = "cards-app") -> dict[str, str]:
    return {"Authorization": f"Bearer {DEMO_API_KEYS[consumer]}"}


def _post(
    client: TestClient, body: dict[str, Any], key: str = "idem-1", consumer: str | None = None
) -> Any:
    who = consumer or (
        body.get("consumer_id") if body.get("consumer_id") in DEMO_API_KEYS else None
    )
    headers = {"Idempotency-Key": key, **_auth(who or "cards-app")}
    return client.post("/v1/decisions", json=body, headers=headers)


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
        ({"consumer_id": "ghost"}, "CONSUMER_MISMATCH"),
        ({"consumer_id": "pix-app"}, "CONSUMER_MISMATCH"),
        ({"cost_center": "CC-9999"}, "COST_CENTER_MISMATCH"),
        ({"use_case": "pix", "value_brl": "10.00"}, "USE_CASE_NOT_ALLOWED"),
    ],
)
def test_consumer_rejections_are_403(
    client: TestClient, overrides: dict[str, Any], code: str
) -> None:
    response = _post(client, _body(**overrides), consumer="cards-app")
    assert response.status_code == 403
    assert response.json()["error"] == code


@pytest.mark.parametrize(
    "body",
    [
        _body(cost_center=None),
        _body(value_brl=10.5),
        _body(timestamp="2026-12-15T12:00:00"),
        _body(cpf="000.000.000-00"),
    ],
    ids=["missing-cost-center", "float-money", "naive-timestamp", "unknown-field"],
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
    assert client.post("/v1/decisions", json=_body(), headers=_auth()).status_code == 422


def test_consumer_comes_from_the_api_key(client: TestClient) -> None:
    body = {k: v for k, v in _body().items() if k != "consumer_id"}
    response = _post(client, body, consumer="cards-app")
    assert response.status_code == 200


@pytest.mark.parametrize(
    "authorization",
    [
        None,
        "Bearer",
        "Basic dXNlcjpwYXNz",
        "Bearer aao_democards_wrong-secret-wrong-secret-wrong-secret",
        "Bearer aao_unknown01_demo-cards-app-synthetic-not-secret",
        "Bearer not-a-key",
    ],
)
def test_missing_or_bad_key_is_401(client: TestClient, authorization: str | None) -> None:
    headers = {"Idempotency-Key": "k"}
    if authorization is not None:
        headers["Authorization"] = authorization
    response = client.post("/v1/decisions", json=_body(), headers=headers)
    assert response.status_code == 401
    assert response.json()["error"] == "UNAUTHENTICATED"
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_p95_latency_within_budget_with_simulated_providers() -> None:
    settings = Settings()  # default simulator latencies (20 ms device, 40 ms bureau)
    client = TestClient(create_app(build_runtime(settings)))
    timings: list[float] = []
    for i in range(40):
        start = time.perf_counter()
        assert _post(client, _body(), key=f"k-{i}").status_code == 200
        timings.append((time.perf_counter() - start) * 1000)
    p95 = statistics.quantiles(timings, n=20)[-1]
    assert p95 < settings.decision_timeout_ms


def test_same_event_decided_again_with_a_new_key_opens_a_new_challenge(
    client: TestClient,
) -> None:
    body = _body(device_id="dev-demo-emulator")  # SUBSTANTIAL step-up
    first, second = (_post(client, body, key=key) for key in ("idem-a", "idem-b"))
    assert first.status_code == second.status_code == 200
    assert first.json()["outcome"] == second.json()["outcome"] == "step_up"
    assert first.json()["challenge_id"] != second.json()["challenge_id"]


def test_concurrent_duplicate_write_is_409_not_500() -> None:
    from orchestrator.domain.audit import DuplicateEntryError

    class _Journal:
        async def record(self, **_: Any) -> None:
            raise DuplicateEntryError("seq taken")

    runtime = build_runtime(Settings(sim_device_latency_ms=0, sim_bureau_latency_ms=0))
    runtime.decisions.journal = _Journal()  # type: ignore[assignment]
    response = _post(TestClient(create_app(runtime)), _body())
    assert response.status_code == 409
    assert response.json()["error"] == "DUPLICATE_ENTRY"


def test_network_and_coarse_location_are_optional_and_rounded() -> None:
    runtime = build_runtime(Settings(sim_device_latency_ms=0, sim_bureau_latency_ms=0))
    client = TestClient(create_app(runtime))
    body = _body(network_id="net-home-0001", location={"lat": -23.5512, "lon": -46.6339})
    assert _post(client, body).status_code == 200
    (entry,) = asyncio.run(runtime.inspection.audit.for_event(UUID(body["event_id"])))
    assert entry.payload["event"]["network_id"] == "net-home-0001"
    assert entry.payload["event"]["location"] == {"lat": -23.6, "lon": -46.6}
    row = decision_row(entry)
    assert (row["network_id"], row["geo_lat"], row["geo_lon"]) == ("net-home-0001", -23.6, -46.6)
    bad = _body(location={"lat": 91, "lon": 0})
    assert _post(client, bad, key="idem-2").status_code == 422


# --- CPF with the decision (ADR-0051); every CPF here is SYNTHETIC ---------------------


def _identity_client() -> tuple[TestClient, Any]:
    settings = Settings(sim_device_latency_ms=0, sim_bureau_latency_ms=0)
    runtime = build_runtime(settings)
    return TestClient(create_app(runtime)), runtime


def test_cpf_is_linked_sealed_and_never_echoed() -> None:
    from orchestrator.domain.cpf import format_cpf, synthetic_cpf

    client, runtime = _identity_client()
    cpf = synthetic_cpf(3)
    body = _body(customer_document=format_cpf(cpf))
    response = _post(client, body)
    assert response.status_code == 200
    assert cpf not in response.text and format_cpf(cpf) not in response.text
    found = asyncio.run(runtime.identity.customers(cpf))
    assert [(c.consumer_id, c.subject_id) for c in found] == [("cards-app", "subj-synthetic-0001")]
    # The decision itself never carries it: not in the audit trail.
    entries = asyncio.run(runtime.inspection.audit.read())
    assert all(cpf not in str(entry.payload) for entry in entries)
    # A retry with the same key and CPF replays the decision; the link stays one.
    again = _post(client, body)
    assert again.status_code == 200
    assert again.headers["Idempotent-Replayed"] == "true"


def test_another_cpf_for_the_same_decision_is_409() -> None:
    from orchestrator.domain.cpf import synthetic_cpf

    client, _ = _identity_client()
    body = _body(customer_document=synthetic_cpf(3))
    assert _post(client, body).status_code == 200
    clash = _post(client, {**body, "customer_document": synthetic_cpf(4)})
    assert clash.status_code == 409
    assert clash.json()["error"] == "CUSTOMER_DOCUMENT_CONFLICT"


@pytest.mark.parametrize("document", ["123.456.789-10", "111.111.111-11", "12345"])
def test_invalid_cpf_is_422_and_nothing_is_decided(document: str) -> None:
    client, runtime = _identity_client()
    body = _body(customer_document=document)
    response = _post(client, body)
    assert response.status_code == 422
    assert response.json()["error"] == "INVALID_CUSTOMER_DOCUMENT"
    assert document not in response.text
    # Nothing was decided: the same key with a valid body is a fresh decision.
    fresh = _post(client, {k: v for k, v in body.items() if k != "customer_document"})
    assert fresh.headers["Idempotent-Replayed"] == "false"
    assert runtime is not None


def test_cpf_of_the_wrong_type_is_422_without_echo() -> None:
    client, _ = _identity_client()
    response = _post(client, _body(customer_document=12345678909))
    assert response.status_code == 422
    assert "12345678909" not in response.text
    assert response.json()["detail"][0]["loc"] == ["body", "customer_document"]
