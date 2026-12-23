"""The HTTP adapter fails closed: no answer that fits the contract is no decision."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import httpx
import pytest

from bank_sim.adapters.orchestrator_http import HttpOrchestrator
from bank_sim.ports.orchestrator import (
    DecisionRequest,
    OrchestratorRejectedError,
    OrchestratorUnavailableError,
)
from tests.fake_orchestrator import API_KEY

REQUEST = DecisionRequest(
    event_id=uuid4(),
    cost_center="CC-5500",
    business_unit="digital-bank",
    use_case="login",
    subject_id="bank-cust-1",
    device_id="bank-dev-0123456789abcdef",
    timestamp=datetime(2026, 12, 22, tzinfo=UTC),
)


def _client(handler: httpx.MockTransport) -> HttpOrchestrator:
    return HttpOrchestrator(
        httpx.AsyncClient(transport=handler, base_url="http://orchestrator.test"), API_KEY
    )


def _answer(status: int, **kwargs: object) -> HttpOrchestrator:
    return _client(httpx.MockTransport(lambda _: httpx.Response(status, **kwargs)))  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "adapter",
    [
        _answer(500, json={"error": "X"}),
        _answer(401, json={"error": "UNAUTHENTICATED"}),
        _answer(403, json={"error": "CONSUMER_INACTIVE"}),
        _answer(200, text="not json"),
        _answer(200, json=["a", "list"]),
        _answer(200, json={"outcome": "allow"}),  # no event_id: does not fit the contract
    ],
)
async def test_no_usable_answer_is_unavailable(adapter: HttpOrchestrator) -> None:
    with pytest.raises(OrchestratorUnavailableError):
        await adapter.decide(REQUEST, "key-1")


async def test_a_transport_error_is_unavailable() -> None:
    def boom(_: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow")

    with pytest.raises(OrchestratorUnavailableError, match="ReadTimeout"):
        await _client(httpx.MockTransport(boom)).challenge(uuid4())


async def test_a_4xx_carries_only_its_code() -> None:
    adapter = _answer(422, json={"error": "INVALID_APP_SIGNALS", "detail": "secret"})
    with pytest.raises(OrchestratorRejectedError) as caught:
        await adapter.decide(REQUEST, "key-1")
    assert (caught.value.status, caught.value.code) == (422, "INVALID_APP_SIGNALS")
    assert "secret" not in str(caught.value)
    with pytest.raises(OrchestratorRejectedError) as unnamed:
        await _answer(400, json=["x"]).decide(REQUEST, "key-1")
    assert unnamed.value.code == "REJECTED"


async def test_review_404_is_none_and_the_body_sends_money_as_a_string() -> None:
    assert await _answer(404, json={"error": "NOT_FOUND"}).review(uuid4()) is None
    body = REQUEST.model_copy(update={"value_brl": Decimal("10")}).body()
    assert body["value_brl"] == "10.00"
    assert "customer_document" not in body and "app_signals" not in body
