from decimal import Decimal

import pytest
from pydantic import ValidationError

from orchestrator.domain.llm import (
    INPUT_ITEM,
    OUTPUT_ITEM,
    LlmMessage,
    LlmRequest,
    LlmResponse,
    LlmUsage,
    llm_charges,
)
from orchestrator.domain.pii import MaskedText, mask

PRICES = {
    ("llm_input_mtok", "claude-opus-5-5"): Decimal("22.0000"),
    ("llm_output_mtok", "claude-opus-5-5"): Decimal("110.0000"),
    ("llm_cache_read_mtok", "claude-opus-5-5"): Decimal("1.1000"),
    ("llm_cache_write_mtok", "claude-opus-5-5"): Decimal("27.5000"),
    ("llm_input_mtok", "claude-opus-4-8"): Decimal("27.5000"),
    ("llm_output_mtok", "claude-opus-4-8"): Decimal("137.5000"),
}


def _price(item: str, model: str) -> tuple[Decimal, str]:
    try:
        return PRICES[(item, model)], "v1"
    except KeyError as exc:
        raise LookupError(item) from exc


def test_request_only_takes_masked_text() -> None:
    request = LlmRequest(
        purpose="decision-explainer",
        system=mask("Explain decisions."),
        messages=(LlmMessage(role="user", content=mask("CPF 123.456.789-09")),),
    )
    assert request.model == "claude-opus-5-5"
    assert request.messages[0].content.text == "CPF [CPF_1]"
    with pytest.raises(ValidationError):
        LlmMessage(role="user", content="raw text")  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        LlmRequest(purpose="x", system=MaskedText(text="s"), messages=())


def test_each_attempt_is_priced_at_its_own_model() -> None:
    response = LlmResponse(
        text="ok",
        stop_reason="end_turn",
        model="claude-opus-4-8",
        attempts=(
            LlmUsage(model="claude-opus-5-5", input_tokens=1000, output_tokens=0),
            LlmUsage(
                model="claude-opus-4-8",
                input_tokens=2_000,
                output_tokens=500,
                cache_read_tokens=0,
            ),
        ),
    )
    assert response.fallback_used
    assert not response.refused
    charges = llm_charges(response, "claude-opus-5-5", _price)
    assert [(c.item, c.model, c.tokens, c.cost_brl) for c in charges] == [
        (INPUT_ITEM, "claude-opus-5-5", 1000, Decimal("0.0220")),
        (INPUT_ITEM, "claude-opus-4-8", 2000, Decimal("0.0550")),
        (OUTPUT_ITEM, "claude-opus-4-8", 500, Decimal("0.0688")),  # 0.06875 rounds half up
    ]
    assert all(c.priced_as is None for c in charges)


def test_a_model_without_price_is_priced_as_the_requested_one() -> None:
    response = LlmResponse(
        text="",
        stop_reason="refusal",
        model="claude-unknown",
        attempts=(
            LlmUsage(
                model="claude-unknown",
                input_tokens=10,
                output_tokens=0,
                cache_read_tokens=5000,
                cache_write_tokens=100,
            ),
        ),
        refusal_category="cyber",
    )
    assert response.refused
    assert not response.fallback_used
    charges = llm_charges(response, "claude-opus-5-5", _price)
    assert {c.priced_as for c in charges} == {"claude-opus-5-5"}
    assert [c.cost_brl for c in charges] == [
        Decimal("0.0002"),
        Decimal("0.0055"),
        Decimal("0.0028"),
    ]
