"""The US dollar meter and cap of an eval run."""

from decimal import Decimal

import pytest

from orchestrator.adapters.llm_fake import FakeLlm
from orchestrator.domain.llm import LlmMessage, LlmRequest, LlmUsage
from orchestrator.domain.pii import mask
from orchestrator.evals.cost import (
    UNKNOWN_MODEL,
    USD_PRICES,
    EvalBudgetExceededError,
    RecordingLlm,
)
from orchestrator.ports.llm import LlmUnavailableError


def _request(text: str = "um dois três", max_tokens: int = 100) -> LlmRequest:
    return LlmRequest(
        purpose="decision-explainer",
        system=mask("sistema"),
        messages=(LlmMessage(role="user", content=mask(text)),),
        model="claude-opus-5-5",
        max_tokens=max_tokens,
    )


def test_prices_per_million_tokens() -> None:
    usage = LlmUsage(
        model="claude-opus-5-5",
        input_tokens=1_000_000,
        output_tokens=100_000,
        cache_read_tokens=1_000_000,
        cache_write_tokens=0,
    )
    assert USD_PRICES["claude-opus-5-5"].cost(usage) == Decimal("6.2")
    assert UNKNOWN_MODEL.output > max(p.output for p in USD_PRICES.values())


async def test_records_requests_tokens_and_dollars() -> None:
    recorder = RecordingLlm(FakeLlm(lambda _r: "quatro palavras de resposta"), cap_usd=Decimal(5))
    await recorder.complete(_request())
    await recorder.complete(_request())
    assert recorder.calls == 2
    assert len(recorder.requests) == 2
    assert (recorder.input_tokens, recorder.output_tokens) == (8, 8)
    # 8 input tokens at US$ 4/MTok and 8 output tokens at US$ 20/MTok.
    assert recorder.spent_usd == Decimal("0.000192")
    assert not recorder.capped


async def test_free_backend_spends_nothing() -> None:
    recorder = RecordingLlm(FakeLlm(), cap_usd=Decimal("0.000001"), free=True)
    await recorder.complete(_request(max_tokens=64_000))
    assert recorder.spent_usd == 0
    assert recorder.worst_case(_request(max_tokens=64_000)) == 0


async def test_a_call_that_could_pass_the_cap_is_not_sent() -> None:
    inner = FakeLlm()
    # Worst case of 1000 output tokens at the unknown-model price: US$ 0.05.
    recorder = RecordingLlm(inner, cap_usd=Decimal("0.04"))
    assert recorder.worst_case(_request(max_tokens=1000)) > Decimal("0.05")
    with pytest.raises(EvalBudgetExceededError, match=r"cap of US\$ 0.04"):
        await recorder.complete(_request(max_tokens=1000))
    assert recorder.capped
    assert inner.requests == []
    assert recorder.calls == 0
    # The gateway treats it as "no answer": nothing is billed.
    assert issubclass(EvalBudgetExceededError, LlmUnavailableError)
    await recorder.complete(_request(max_tokens=10))
    assert recorder.calls == 1
