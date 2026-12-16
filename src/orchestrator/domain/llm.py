"""LLM requests, responses and their cost (Phase 3, ADR-0018). Out of the decision path.

A request only carries :class:`~orchestrator.domain.pii.MaskedText`, so personal data cannot
reach a model by construction. Costs are computed from the token usage the provider reports,
per attempt: with server-side fallback, a declined attempt and the model that took over are
priced at their own models' rates.
"""

from collections.abc import Callable
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from pydantic import BaseModel, Field

from orchestrator.domain.pii import MaskedText
from orchestrator.domain.primitives import BRL, FROZEN, Identifier

DEFAULT_MODEL = "claude-opus-5-5"
Effort = Literal["low", "medium", "high", "xhigh", "max"]

#: Billable items of the price catalog, priced per million tokens of each kind.
INPUT_ITEM = "llm_input_mtok"
OUTPUT_ITEM = "llm_output_mtok"
CACHE_READ_ITEM = "llm_cache_read_mtok"
CACHE_WRITE_ITEM = "llm_cache_write_mtok"
_MILLION = Decimal(1_000_000)
_CENT = Decimal("0.0001")


class LlmMessage(BaseModel):
    model_config = FROZEN

    role: Literal["user", "assistant"]
    content: MaskedText


class LlmRequest(BaseModel):
    """One call. ``purpose`` names the agent or feature asking (``decision-explainer``...)."""

    model_config = FROZEN

    purpose: Identifier
    system: MaskedText
    messages: tuple[LlmMessage, ...] = Field(min_length=1)
    model: Identifier = DEFAULT_MODEL
    max_tokens: int = Field(default=2048, ge=1, le=64_000)
    effort: Effort = "medium"


class LlmUsage(BaseModel):
    """Tokens of one attempt, as the provider reported them."""

    model_config = FROZEN

    model: Identifier
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    cache_read_tokens: int = Field(default=0, ge=0)
    cache_write_tokens: int = Field(default=0, ge=0)

    def by_item(self) -> dict[str, int]:
        return {
            INPUT_ITEM: self.input_tokens,
            OUTPUT_ITEM: self.output_tokens,
            CACHE_READ_ITEM: self.cache_read_tokens,
            CACHE_WRITE_ITEM: self.cache_write_tokens,
        }


class LlmResponse(BaseModel):
    """The answer. Check ``stop_reason`` first: a ``refusal`` has no usable text."""

    model_config = FROZEN

    text: str
    stop_reason: str
    #: Model that produced the returned message (a fallback model, after a refusal).
    model: Identifier
    #: Every attempt of the call, billed separately (one entry without fallback).
    attempts: tuple[LlmUsage, ...] = Field(min_length=1)
    refusal_category: str | None = None

    @property
    def refused(self) -> bool:
        return self.stop_reason == "refusal"

    @property
    def fallback_used(self) -> bool:
        return len({a.model for a in self.attempts}) > 1


class LlmCharge(BaseModel):
    """Cost of one kind of token of one attempt."""

    model_config = FROZEN

    item: Identifier
    model: Identifier
    tokens: int = Field(ge=1)
    price_per_mtok_brl: BRL
    price_version: str
    cost_brl: BRL
    #: The attempt's model had no price; it was priced as the requested model.
    priced_as: Identifier | None = None


PriceLookup = Callable[[str, str], tuple[Decimal, str]]


def llm_charges(response: LlmResponse, requested_model: str, price: PriceLookup) -> list[LlmCharge]:
    """Price every token kind of every attempt. ``price(item, model)`` raises ``LookupError``
    when the catalog has no price; the requested model's price is then used and recorded."""
    charges = []
    for attempt in response.attempts:
        for item, tokens in attempt.by_item().items():
            if tokens == 0:
                continue
            priced_as = None
            try:
                unit, version = price(item, attempt.model)
            except LookupError:
                unit, version = price(item, requested_model)
                priced_as = requested_model
            cost = (unit * tokens / _MILLION).quantize(_CENT, rounding=ROUND_HALF_UP)
            charges.append(
                LlmCharge(
                    item=item,
                    model=attempt.model,
                    tokens=tokens,
                    price_per_mtok_brl=unit,
                    price_version=version,
                    cost_brl=cost,
                    priced_as=priced_as,
                )
            )
    return charges
