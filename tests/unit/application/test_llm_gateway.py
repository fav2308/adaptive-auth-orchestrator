"""LLM gateway: consumer check, metering per attempt, audit without prompt text (ADR-0018)."""

import asyncio
import json
from decimal import Decimal
from typing import Any

import pytest

from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
from orchestrator.adapters.consumer_registry_memory import (
    SYNTHETIC_CONSUMERS,
    InMemoryConsumerRegistry,
    synthetic_registry,
)
from orchestrator.adapters.cost_ledger_memory import InMemoryCostLedger
from orchestrator.adapters.decision_journal_memory import InMemoryDecisionJournal
from orchestrator.adapters.llm_fake import FakeLlm
from orchestrator.adapters.llm_tracer_memory import InMemoryLlmTracer
from orchestrator.adapters.price_catalog_memory import synthetic_price_catalog
from orchestrator.application.llm_gateway import AUDIT_TYPE, LlmGateway
from orchestrator.domain.audit import verify_chain
from orchestrator.domain.enums import CostCategory, UseCase
from orchestrator.domain.errors import ConsumerRejectedError
from orchestrator.domain.llm import LlmMessage, LlmRequest, LlmResponse, LlmUsage
from orchestrator.domain.pii import mask
from orchestrator.domain.pricing import UnknownPriceError
from orchestrator.ports.llm import LlmUnavailableError
from tests.factories import EVENT_ID, FIXED_NOW, make_context

RISK = make_context(
    consumer_id="risk-platform", cost_center="CC-9100", business_unit="risk", use_case=UseCase.PIX
)
RAW = "CPF 123.456.789-09 do cliente"
REQUEST = LlmRequest(
    purpose="decision-explainer",
    system=mask("Explain the decision in Portuguese."),
    messages=(LlmMessage(role="user", content=mask(RAW)),),
)


def _gateway(client: Any, consumers: Any = None, **kw: Any) -> tuple[LlmGateway, Any, Any]:
    audit, costs = InMemoryAuditLog(), InMemoryCostLedger()
    gateway = LlmGateway(
        client=client,
        consumers=consumers or synthetic_registry(),
        prices=synthetic_price_catalog(),
        journal=InMemoryDecisionJournal(audit, costs),
        clock=lambda: FIXED_NOW,
        **kw,
    )
    return gateway, audit, costs


async def test_answer_is_billed_to_the_caller_and_audited_without_text() -> None:
    fake = FakeLlm(lambda _r: " ".join(["palavra"] * 1000))
    gateway, audit, costs = _gateway(fake)
    response = await gateway.complete(RISK, REQUEST, about_event_id=EVENT_ID)
    assert response.attempts[0].output_tokens == 1000
    # What the model received was masked.
    assert fake.requests[0].messages[0].content.text == "CPF [CPF_1] do cliente"

    events = await costs.for_event(EVENT_ID)
    assert {(e.item, e.category, e.provider) for e in events} == {
        ("llm_input_mtok", CostCategory.LLM, "claude-opus-5-5"),
        ("llm_output_mtok", CostCategory.LLM, "claude-opus-5-5"),
    }
    assert all(e.context == RISK for e in events)
    output = next(e for e in events if e.item == "llm_output_mtok")
    assert output.cost_brl == Decimal("0.1100")  # 1000 tokens x 110 BRL / MTok
    assert output.price_version == "synthetic-llm-2026-12"

    (entry,) = await audit.for_event(EVENT_ID)
    assert entry.type == AUDIT_TYPE
    payload: Any = entry.payload
    assert payload["purpose"] == "decision-explainer"
    assert payload["prompt"]["masked"] == {"CPF": 1}
    assert len(payload["prompt"]["sha256"]) == 64
    assert payload["response"]["chars"] == len(response.text)
    assert payload["error"] is None
    assert payload["total_cost_brl"] == str(sum(e.cost_brl for e in events))
    assert payload["budget"]["over_budget_cost_event_ids"] == []
    dumped = json.dumps(payload)
    assert "123.456.789-09" not in dumped
    assert "do cliente" not in dumped  # no prompt text at all, masked or not
    assert verify_chain(await audit.read())


async def test_unregistered_consumer_is_rejected_before_any_call() -> None:
    fake = FakeLlm()
    gateway, audit, _ = _gateway(fake)
    with pytest.raises(ConsumerRejectedError):
        await gateway.complete(make_context(consumer_id="ghost"), REQUEST)
    assert fake.requests == []
    assert not await audit.read()


async def test_unpriced_model_is_refused_before_any_call() -> None:
    fake = FakeLlm()
    gateway, _, _ = _gateway(fake)
    request = REQUEST.model_copy(update={"model": "claude-unpriced"})
    with pytest.raises(UnknownPriceError):
        await gateway.complete(RISK, request)
    assert fake.requests == []


async def test_refusal_is_answered_and_billed() -> None:
    gateway, audit, costs = _gateway(FakeLlm(refuse=True))
    response = await gateway.complete(RISK, REQUEST, about_event_id=EVENT_ID)
    assert response.refused
    (event,) = await costs.for_event(EVENT_ID)
    assert event.item == "llm_input_mtok"
    (entry,) = await audit.for_event(EVENT_ID)
    payload: Any = entry.payload
    assert payload["response"]["stop_reason"] == "refusal"
    assert payload["response"]["refusal_category"] == "fake"


class _Slow:
    async def complete(self, request: LlmRequest) -> LlmResponse:
        await asyncio.sleep(5)
        raise AssertionError  # pragma: no cover


@pytest.mark.parametrize(
    ("client", "error"),
    [
        (FakeLlm(fail=LlmUnavailableError("down")), "LlmUnavailableError"),
        (FakeLlm(fail=RuntimeError("bug")), "RuntimeError"),
        (_Slow(), "TimeoutError"),
    ],
)
async def test_failure_is_audited_and_not_billed(client: Any, error: str) -> None:
    gateway, audit, costs = _gateway(client, timeout_s=0.01)
    with pytest.raises(LlmUnavailableError):
        await gateway.complete(RISK, REQUEST, about_event_id=EVENT_ID)
    assert not await costs.for_event(EVENT_ID)
    (entry,) = await audit.for_event(EVENT_ID)
    payload: Any = entry.payload
    assert payload["error"] == error
    assert payload["response"] is None
    assert payload["cost_event_ids"] == []


class _Fallback:
    async def complete(self, request: LlmRequest) -> LlmResponse:
        return LlmResponse(
            text="ok",
            stop_reason="end_turn",
            model="claude-other",
            attempts=(
                LlmUsage(model=request.model, input_tokens=100, output_tokens=0),
                LlmUsage(model="claude-other", input_tokens=100, output_tokens=10),
            ),
        )


async def test_fallback_attempts_are_billed_and_unpriced_models_flagged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    gateway, audit, costs = _gateway(_Fallback())
    await gateway.complete(RISK, REQUEST, about_event_id=EVENT_ID)
    assert {e.provider for e in await costs.for_event(EVENT_ID)} == {
        "claude-opus-5-5",
        "claude-other",
    }
    (entry,) = await audit.for_event(EVENT_ID)
    payload: Any = entry.payload
    assert payload["response"]["fallback_used"] is True
    assert {c["priced_as"] for c in payload["charges"]} == {None, "claude-opus-5-5"}
    assert "no price for claude-other" in caplog.text


async def test_over_budget_is_flagged_but_never_blocks() -> None:
    tiny = [
        c.model_copy(update={"monthly_budget_brl": Decimal("0.0001")})
        if c.consumer_id == "risk-platform"
        else c
        for c in SYNTHETIC_CONSUMERS
    ]
    gateway, _, costs = _gateway(FakeLlm(), InMemoryConsumerRegistry(tiny))
    first = await gateway.complete(RISK, REQUEST, about_event_id=EVENT_ID)
    again = await gateway.complete(RISK, REQUEST, about_event_id=EVENT_ID)
    assert first.text and again.text
    assert any(e.over_budget for e in await costs.for_event(EVENT_ID))


async def test_without_about_event_the_call_id_links_cost_and_audit() -> None:
    gateway, audit, costs = _gateway(FakeLlm())
    await gateway.complete(RISK, REQUEST)
    (entry,) = await audit.read()
    payload: Any = entry.payload
    assert str(entry.event_id) == payload["call_id"]
    assert len(await costs.for_event(entry.event_id)) == 2


async def test_complete_metered_returns_the_recorded_cost() -> None:
    gateway, _, costs = _gateway(FakeLlm(lambda _r: "uma resposta curta"))
    metered = await gateway.complete_metered(RISK, REQUEST, about_event_id=EVENT_ID)
    recorded = await costs.for_event(EVENT_ID)
    assert metered.cost_brl == sum((c.cost_brl for c in recorded), Decimal(0))
    assert metered.cost_brl > 0
    assert metered.response.text == "uma resposta curta"


class _SlowTracer:
    async def record(self, trace: Any) -> None:
        await asyncio.sleep(5)


async def test_each_call_is_traced_with_masked_text_only() -> None:
    tracer = InMemoryLlmTracer()
    # The model echoes personal data it never received: the trace masks it again.
    fake = FakeLlm(lambda _r: "Resposta para joao@example.com")
    gateway, _, costs = _gateway(fake, tracer=tracer)
    metered = await gateway.complete_metered(RISK, REQUEST, about_event_id=EVENT_ID)
    (trace,) = tracer.traces
    assert trace.trace_id == EVENT_ID and trace.purpose == "decision-explainer"
    assert trace.input == (
        ("system", "Explain the decision in Portuguese."),
        ("user", "CPF [CPF_1] do cliente"),
    )
    assert trace.output == "Resposta para [EMAIL_1]"
    assert trace.cost_brl == metered.cost_brl > 0
    assert trace.context == RISK and trace.error is None
    assert trace.started_at == trace.ended_at == FIXED_NOW
    assert len(await costs.for_event(EVENT_ID)) == 2


@pytest.mark.parametrize(
    "tracer_kind", ["failing", "slow"], ids=["tracer raises", "tracer times out"]
)
async def test_a_tracer_problem_never_fails_the_call(
    tracer_kind: str, caplog: pytest.LogCaptureFixture
) -> None:
    tracer: Any = (
        InMemoryLlmTracer(fail=RuntimeError("langfuse down"))
        if tracer_kind == "failing"
        else _SlowTracer()
    )
    gateway, _, _ = _gateway(FakeLlm(lambda _r: "ok"), tracer=tracer, tracer_timeout_s=0.01)
    response = await gateway.complete(RISK, REQUEST, about_event_id=EVENT_ID)
    assert response.text == "ok"
    assert "LLM trace not sent" in caplog.text


async def test_a_failed_call_is_traced_as_an_error() -> None:
    tracer = InMemoryLlmTracer()
    gateway, _, _ = _gateway(FakeLlm(fail=LlmUnavailableError("down")), tracer=tracer)
    with pytest.raises(LlmUnavailableError):
        await gateway.complete(RISK, REQUEST)
    (trace,) = tracer.traces
    assert trace.error == "LlmUnavailableError"
    assert trace.output is None and trace.attempts == () and trace.cost_brl == 0
    assert trace.trace_id == trace.call_id  # no agent run: the call is its own trace
