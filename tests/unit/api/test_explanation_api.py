"""GET /v1/decisions/{event_id}/explanation (ADR-0020)."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
from orchestrator.adapters.challenge_store_memory import InMemoryChallengeStore
from orchestrator.adapters.cost_ledger_memory import InMemoryCostLedger
from orchestrator.adapters.decision_journal_memory import InMemoryDecisionJournal
from orchestrator.adapters.llm_anthropic import AnthropicLlm
from orchestrator.adapters.llm_fake import FakeLlm
from orchestrator.agents.explainer import template_answer
from orchestrator.bootstrap import build_runtime, llm_client
from orchestrator.config import Settings
from orchestrator.main import create_app
from tests.unit.api.test_decisions_api import _auth, _body, _post

SETTINGS = Settings(sim_device_latency_ms=0, sim_bureau_latency_ms=0)


def _client(**settings: object) -> TestClient:
    return TestClient(create_app(build_runtime(SETTINGS.model_copy(update=settings))))


def test_explanation_of_a_decision() -> None:
    client = _client(llm_backend="fake")
    body = _body(device_id="dev-demo-emulator")
    assert _post(client, body).json()["outcome"] == "step_up"
    url = f"/v1/decisions/{body['event_id']}/explanation"
    response = client.get(url, headers=_auth())
    assert response.status_code == 200
    data = response.json()
    assert data["event_id"] == body["event_id"]
    assert data["audience"] == "internal"
    assert data["factors"][0]["reason_code"] == "DEVICE_EMULATOR"
    assert data["cached"] is False
    again = client.get(url, headers=_auth()).json()
    assert again["cached"] is True
    assert again["run_id"] == data["run_id"]


def test_errors() -> None:
    client = _client(llm_backend="fake")
    body = _body()
    _post(client, body)
    url = f"/v1/decisions/{body['event_id']}/explanation"
    assert client.get(url).status_code == 401
    other = client.get(url, headers=_auth("pix-app"))
    assert other.status_code == 404
    assert other.json()["error"] == "DECISION_NOT_FOUND"
    assert client.get(f"/v1/decisions/{uuid4()}/explanation", headers=_auth()).status_code == 404


def test_disabled_by_default() -> None:
    client = _client()
    body = _body()
    _post(client, body)
    response = client.get(f"/v1/decisions/{body['event_id']}/explanation", headers=_auth())
    assert response.status_code == 503
    assert response.json()["error"] == "EXPLAINER_DISABLED"


def test_failed_run_is_503_and_the_decision_stands() -> None:
    runtime = build_runtime(SETTINGS, llm=FakeLlm(refuse=True))
    client = TestClient(create_app(runtime))
    body = _body()
    decision = _post(client, body).json()
    response = client.get(f"/v1/decisions/{body['event_id']}/explanation", headers=_auth())
    assert response.status_code == 503
    assert response.json()["error"] == "EXPLANATION_UNAVAILABLE"
    assert _post(client, body).json() == decision


def test_llm_backends() -> None:
    assert llm_client(SETTINGS) is None
    fake = llm_client(SETTINGS.model_copy(update={"llm_backend": "fake"}))
    assert isinstance(fake, FakeLlm)
    assert fake.script is template_answer


def test_anthropic_backend_and_persistent_storage_need_their_parts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "placeholder-not-a-key")
    real = llm_client(SETTINGS.model_copy(update={"llm_backend": "anthropic"}))
    assert isinstance(real, AnthropicLlm)

    audit, costs = InMemoryAuditLog(), InMemoryCostLedger()
    journal = InMemoryDecisionJournal(audit, costs)
    stores = (object(), costs, journal, InMemoryChallengeStore())
    with pytest.raises(ValueError, match="agent store"):
        build_runtime(SETTINGS, stores=stores, llm=FakeLlm())  # type: ignore[arg-type]
