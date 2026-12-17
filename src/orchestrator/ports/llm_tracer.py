"""Where LLM calls are traced for debugging (ADR-0037). Optional: off by default.

A trace carries **masked text only**: the request as it left the gateway (``MaskedText``) and
the answer masked again. It never reaches the decision path, and a tracer failure never fails
the call.
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Protocol
from uuid import UUID

from orchestrator.domain.context import ConsumptionContext
from orchestrator.domain.llm import LlmUsage


@dataclass(frozen=True, slots=True)
class LlmTrace:
    """One LLM call. ``trace_id`` groups the calls of one agent run (or is the call's own)."""

    trace_id: UUID
    call_id: UUID
    purpose: str
    context: ConsumptionContext
    started_at: datetime
    ended_at: datetime
    requested_model: str
    effort: str
    #: ``system`` and each message, already masked.
    input: tuple[tuple[str, str], ...]
    #: The answer, masked again (``None`` when there was none).
    output: str | None
    answered_by: str | None
    stop_reason: str | None
    attempts: tuple[LlmUsage, ...]
    cost_brl: Decimal
    error: str | None


class LlmTracer(Protocol):
    async def record(self, trace: LlmTrace) -> None:
        """Send one trace. May raise: the gateway logs it and carries on."""
        ...
