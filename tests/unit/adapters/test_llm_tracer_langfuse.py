"""Langfuse tracer: the ingestion batch, errors, and the retention purge (mock transport)."""

import json
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

import httpx
import pytest

from orchestrator.adapters.llm_tracer_langfuse import LangfuseError, LangfuseTracer
from orchestrator.domain.enums import UseCase
from orchestrator.domain.llm import LlmUsage
from orchestrator.ports.llm_tracer import LlmTrace
from tests.factories import FIXED_NOW, make_context

RUN = UUID("00000000-0000-4000-8000-000000000001")
CALL = UUID("00000000-0000-4000-8000-000000000002")
TRACE = LlmTrace(
    trace_id=RUN,
    call_id=CALL,
    purpose="case-reviewer",
    context=make_context(
        consumer_id="risk-platform",
        cost_center="CC-9100",
        business_unit="risk",
        use_case=UseCase.PIX,
    ),
    started_at=FIXED_NOW,
    ended_at=FIXED_NOW + timedelta(seconds=3),
    requested_model="claude-opus-5-5",
    effort="high",
    input=(("system", "sistema"), ("user", "CPF [CPF_1]")),
    output='{"recommendation": "fraud"}',
    answered_by="claude-opus-5-5",
    stop_reason="end_turn",
    attempts=(
        LlmUsage(model="claude-opus-5-5", input_tokens=100, output_tokens=20, cache_read_tokens=5),
    ),
    cost_brl=Decimal("0.0123"),
    error=None,
)


class _Server:
    def __init__(self, *, status: int = 207, errors: list[Any] | None = None, pages: int = 1):
        self.requests: list[httpx.Request] = []
        self.status, self.errors, self.pages = status, errors or [], pages

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.method == "POST":
            return httpx.Response(self.status, json={"successes": [], "errors": self.errors})
        if request.method == "GET":
            page = int(request.url.params["page"])
            data = [{"id": f"t{page}-{n}"} for n in range(2)]
            return httpx.Response(
                self.status, json={"data": data, "meta": {"page": page, "totalPages": self.pages}}
            )
        return httpx.Response(self.status, json={"message": "ok"})


def _tracer(server: _Server) -> LangfuseTracer:
    return LangfuseTracer(
        "http://langfuse:3000/", "pk-test", "sk-test", transport=httpx.MockTransport(server)
    )


async def test_one_call_is_a_trace_and_a_generation() -> None:
    server = _Server()
    await _tracer(server).record(TRACE)
    (request,) = server.requests
    assert str(request.url) == "http://langfuse:3000/api/public/ingestion"
    assert request.headers["authorization"].startswith("Basic ")
    trace, generation = json.loads(request.content)["batch"]
    assert trace["type"] == "trace-create"
    assert trace["body"]["id"] == str(RUN)
    assert trace["body"]["tags"] == ["case-reviewer", "pix"]
    assert trace["body"]["metadata"]["cost_center"] == "CC-9100"
    body = generation["body"]
    assert generation["type"] == "generation-create"
    assert (body["id"], body["traceId"]) == (str(CALL), str(RUN))
    assert body["input"][1] == {"role": "user", "content": "CPF [CPF_1]"}
    assert body["usageDetails"]["input"] == 100 and body["usageDetails"]["output"] == 20
    assert body["metadata"]["cost_brl"] == "0.0123"
    assert body["level"] == "DEFAULT" and body["statusMessage"] is None
    assert body["endTime"] == (FIXED_NOW + timedelta(seconds=3)).isoformat()


@pytest.mark.parametrize(
    ("server", "match"),
    [(_Server(status=401), "answered 401"), (_Server(errors=[{"id": "x"}]), "rejected 1")],
)
async def test_refusals_raise(server: _Server, match: str) -> None:
    with pytest.raises(LangfuseError, match=match):
        await _tracer(server).record(TRACE)


async def test_errors_are_traced_at_error_level() -> None:
    server = _Server()
    await _tracer(server).record(replace(TRACE, error="TimeoutError", output=None))
    generation = json.loads(server.requests[0].content)["batch"][1]["body"]
    assert (generation["level"], generation["statusMessage"]) == ("ERROR", "TimeoutError")


async def test_purge_lists_old_traces_then_deletes_them_in_batches() -> None:
    server = _Server(pages=2)
    cutoff = FIXED_NOW - timedelta(days=30)
    assert await _tracer(server).purge(cutoff) == 4
    gets = [r for r in server.requests if r.method == "GET"]
    assert [r.url.params["page"] for r in gets] == ["1", "2"]
    assert gets[0].url.params["toTimestamp"] == cutoff.isoformat()
    (delete,) = [r for r in server.requests if r.method == "DELETE"]
    assert json.loads(delete.content) == {"traceIds": ["t1-0", "t1-1", "t2-0", "t2-1"]}


async def test_purge_stops_on_an_error() -> None:
    with pytest.raises(LangfuseError, match="answered 500"):
        await _tracer(_Server(status=500)).purge(FIXED_NOW)
