"""The only way to call an LLM: consumer check, metering and audit (ADR-0018).

* The caller's consumption context must belong to a registered, active consumer (rule 3).
  Scheduled agent runs use the internal ``risk-platform`` consumer.
* Requests carry ``MaskedText`` only (rule 9); the audit keeps a hash and sizes of the prompt,
  never its text.
* Every answered call is billed at its token usage, per attempt (a refusal is answered and
  billed); a call that fails or times out is audited and not billed, like providers (FR-8).
* When a tracer is configured (ADR-0037), each call is also traced with masked text only;
  a tracer failure is logged and never fails the call.
* LLM cost counts towards the monthly budget and its alerts; it never blocks (decision 4 of the
  Phase 3 plan).

LLM output never feeds the decision path (ADR-0002).
"""

import asyncio
import hashlib
import json
import logging
import time
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import JsonValue

from orchestrator.application.budgets import budgets_for
from orchestrator.application.clock import Clock, IdFactory, new_id, utc_now
from orchestrator.domain.agents import describe_error
from orchestrator.domain.consumer import validate_context
from orchestrator.domain.context import ConsumptionContext
from orchestrator.domain.cost import CostEvent
from orchestrator.domain.enums import CostCategory
from orchestrator.domain.llm import (
    CACHE_READ_ITEM,
    CACHE_WRITE_ITEM,
    INPUT_ITEM,
    OUTPUT_ITEM,
    LlmCharge,
    LlmRequest,
    LlmResponse,
    llm_charges,
)
from orchestrator.domain.pii import mask
from orchestrator.ports.consumer_registry import ConsumerRegistry
from orchestrator.ports.decision_journal import DecisionJournal
from orchestrator.ports.llm import LlmClient, LlmUnavailableError
from orchestrator.ports.llm_tracer import LlmTrace, LlmTracer
from orchestrator.ports.price_catalog import PriceCatalog

logger = logging.getLogger(__name__)

AUDIT_TYPE = "llm_call"


@dataclass(frozen=True, slots=True)
class MeteredResponse:
    """An answer and the BRL it cost (all attempts), as recorded in the cost events."""

    response: LlmResponse
    cost_brl: Decimal


@dataclass
class LlmGateway:
    client: LlmClient
    consumers: ConsumerRegistry
    prices: PriceCatalog
    journal: DecisionJournal
    timeout_s: float = 120.0
    clock: Clock = utc_now
    id_factory: IdFactory = new_id
    #: Optional debugging traces (ADR-0037), masked text only; ``None``: off.
    tracer: LlmTracer | None = None
    tracer_timeout_s: float = 2.0

    async def complete(
        self,
        context: ConsumptionContext,
        request: LlmRequest,
        *,
        about_event_id: UUID | None = None,
    ) -> LlmResponse:
        """Call the model for ``context``; see :meth:`complete_metered`."""
        metered = await self.complete_metered(context, request, about_event_id=about_event_id)
        return metered.response

    async def complete_metered(
        self,
        context: ConsumptionContext,
        request: LlmRequest,
        *,
        about_event_id: UUID | None = None,
    ) -> "MeteredResponse":
        """Call the model for ``context`` and return the answer with what it cost.

        Raises ``ConsumerRejectedError`` before any call, and ``LlmUnavailableError``
        (audited, not billed) when there is no answer.

        The requested model must have prices in the catalog (``UnknownPriceError`` before any
        call), so an answered call can always be billed.
        """
        validate_context(context, await self.consumers.get(context.consumer_id))
        lookup = self._price_at(self.clock())
        for item in (INPUT_ITEM, OUTPUT_ITEM, CACHE_READ_ITEM, CACHE_WRITE_ITEM):
            lookup(item, request.model)
        call_id = self.id_factory()
        event_id = about_event_id or call_id
        started = time.perf_counter()
        started_at = self.clock()
        try:
            async with asyncio.timeout(self.timeout_s):
                response = await self.client.complete(request)
        except Exception as exc:
            await self._record(context, request, call_id, event_id, started, error=exc)
            await self._trace(
                context, request, call_id, event_id, started_at, None, Decimal(0), exc
            )
            if isinstance(exc, LlmUnavailableError):
                raise
            msg = f"LLM call failed: {type(exc).__name__}"
            raise LlmUnavailableError(msg) from exc
        cost = await self._record(context, request, call_id, event_id, started, response=response)
        await self._trace(context, request, call_id, event_id, started_at, response, cost, None)
        return MeteredResponse(response=response, cost_brl=cost)

    async def _trace(
        self,
        context: ConsumptionContext,
        request: LlmRequest,
        call_id: UUID,
        trace_id: UUID,
        started_at: datetime,
        response: LlmResponse | None,
        cost: Decimal,
        error: Exception | None,
    ) -> None:
        if self.tracer is None:
            return
        trace = LlmTrace(
            trace_id=trace_id,
            call_id=call_id,
            purpose=request.purpose,
            context=context,
            started_at=started_at,
            ended_at=max(self.clock(), started_at),
            requested_model=request.model,
            effort=request.effort,
            input=(
                ("system", request.system.text),
                *((m.role, m.content.text) for m in request.messages),
            ),
            output=mask(response.text).text if response else None,
            answered_by=response.model if response else None,
            stop_reason=response.stop_reason if response else None,
            attempts=response.attempts if response else (),
            cost_brl=cost,
            error=type(error).__name__ if error else None,
        )
        try:
            async with asyncio.timeout(self.tracer_timeout_s):
                await self.tracer.record(trace)
        except Exception as exc:  # tracing is best effort: never fails the call
            logger.warning("LLM trace not sent: %s", describe_error(exc))

    async def _record(
        self,
        context: ConsumptionContext,
        request: LlmRequest,
        call_id: UUID,
        event_id: UUID,
        started: float,
        *,
        response: LlmResponse | None = None,
        error: Exception | None = None,
    ) -> Decimal:
        now = self.clock()
        charges = llm_charges(response, request.model, self._price_at(now)) if response else []
        costs = [self._cost_event(context, charge, event_id, now) for charge in charges]
        unpriced = sorted({c.model for c in charges if c.priced_as})
        if unpriced:
            logger.warning("no price for %s; priced as %s", ", ".join(unpriced), request.model)
        total = sum((c.cost_brl for c in costs), Decimal("0.0000"))
        payload: dict[str, JsonValue] = {
            "call_id": str(call_id),
            "context": context.model_dump(mode="json"),
            "purpose": request.purpose,
            "requested_model": request.model,
            "effort": request.effort,
            "max_tokens": request.max_tokens,
            "prompt": _prompt_facts(request),
            "latency_ms": int((time.perf_counter() - started) * 1000),
            "error": type(error).__name__ if error else None,
            "response": (
                {
                    "model": response.model,
                    "stop_reason": response.stop_reason,
                    "refusal_category": response.refusal_category,
                    "fallback_used": response.fallback_used,
                    "chars": len(response.text),
                    "attempts": [a.model_dump(mode="json") for a in response.attempts],
                }
                if response
                else None
            ),
            "charges": [c.model_dump(mode="json") for c in charges],
            "cost_event_ids": [str(c.cost_event_id) for c in costs],
            "total_cost_brl": str(total),
        }
        await self.journal.record(
            cost_events=costs,
            audit_id=self.id_factory(),
            audit_type=AUDIT_TYPE,
            event_id=event_id,
            payload=payload,
            timestamp=now,
            budgets=await budgets_for(self.consumers, costs),
        )
        return total

    def _price_at(self, at: datetime) -> "_Lookup":
        return _Lookup(self.prices, at)

    def _cost_event(
        self, context: ConsumptionContext, charge: LlmCharge, event_id: UUID, now: datetime
    ) -> CostEvent:
        # One event per token kind and attempt; the per-MTok price and the token count are in
        # the audit entry (``charges``), the event holds the call's priced amount.
        return CostEvent(
            cost_event_id=self.id_factory(),
            context=context,
            category=CostCategory.LLM,
            item=charge.item,
            provider=charge.model,
            quantity=1,
            unit_cost_brl=charge.cost_brl,
            cost_brl=charge.cost_brl,
            price_version=charge.price_version,
            triggered_by_event_id=event_id,
            timestamp=now,
        )


@dataclass(frozen=True)
class _Lookup:
    prices: PriceCatalog
    at: datetime

    def __call__(self, item: str, model: str) -> tuple[Decimal, str]:
        entry = self.prices.price_for(item, model, self.at)
        return entry.unit_cost_brl, entry.price_version


def _prompt_facts(request: LlmRequest) -> dict[str, JsonValue]:
    """What the audit keeps of a prompt: a hash, sizes and the masking counts, no text."""
    parts = [request.system, *(m.content for m in request.messages)]
    canonical = json.dumps(
        {
            "system": request.system.text,
            "messages": [[m.role, m.content.text] for m in request.messages],
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    masked: dict[str, int] = {}
    for part in parts:
        for kind, count in part.masked.items():
            masked[kind] = masked.get(kind, 0) + count
    return {
        "sha256": hashlib.sha256(canonical.encode()).hexdigest(),
        "messages": len(request.messages),
        "chars": sum(len(p.text) for p in parts),
        "masked": dict(sorted(masked.items())),
    }
