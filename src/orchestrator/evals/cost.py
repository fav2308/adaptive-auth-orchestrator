"""What an eval run spends, in US dollars, and the cap that stops it (ADR-0036).

The provider bills in US dollars; the platform's BRL price catalog meters the same calls for
showback. The cap guards the provider bill, so it is computed here from the token counts the
provider reports, before and after every call.
"""

from dataclasses import dataclass, field
from decimal import Decimal

from orchestrator.domain.llm import LlmRequest, LlmResponse, LlmUsage
from orchestrator.ports.llm import LlmClient, LlmUnavailableError

_MTOK = Decimal(1_000_000)


@dataclass(frozen=True, slots=True)
class UsdPrice:
    """US dollars per million tokens."""

    input: Decimal
    output: Decimal
    cache_read: Decimal
    cache_write: Decimal

    def cost(self, usage: LlmUsage) -> Decimal:
        return (
            usage.input_tokens * self.input
            + usage.output_tokens * self.output
            + usage.cache_read_tokens * self.cache_read
            + usage.cache_write_tokens * self.cache_write
        ) / _MTOK


#: Public list prices (2026-11). The fake backend is free. An unknown model (a fallback, say)
#: is priced at ``UNKNOWN_MODEL``, above every model the agents may use: the cap stays safe.
USD_PRICES: dict[str, UsdPrice] = {
    "claude-opus-5-5": UsdPrice(Decimal(4), Decimal(20), Decimal("0.20"), Decimal(5)),
    "claude-opus-5": UsdPrice(Decimal(5), Decimal(25), Decimal("0.50"), Decimal("6.25")),
    "claude-opus-4-8": UsdPrice(Decimal(5), Decimal(25), Decimal("0.50"), Decimal("6.25")),
}
UNKNOWN_MODEL = UsdPrice(Decimal(10), Decimal(50), Decimal(1), Decimal("12.50"))
FREE = UsdPrice(Decimal(0), Decimal(0), Decimal(0), Decimal(0))
#: Conservative token estimate of a prompt before it is sent (no tokenizer offline).
CHARS_PER_TOKEN = 2


class EvalBudgetExceededError(LlmUnavailableError):
    """The next call could take the run past its cap in US dollars: it was not sent."""


@dataclass
class RecordingLlm:
    """Wraps the model client: keeps every request as it would leave the process, adds up the
    US dollar cost, and refuses a call whose worst case would pass ``cap_usd``."""

    inner: LlmClient
    cap_usd: Decimal
    free: bool = False
    requests: list[LlmRequest] = field(default_factory=list)
    spent_usd: Decimal = Decimal(0)
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    #: Set when a call was refused for the cap: the harness stops at the next case.
    capped: bool = False

    def price(self, model: str) -> UsdPrice:
        return FREE if self.free else USD_PRICES.get(model, UNKNOWN_MODEL)

    def worst_case(self, request: LlmRequest) -> Decimal:
        """Upper bound of one call: the whole prompt and ``max_tokens`` of output, priced at
        the dearer of the requested model and an unknown fallback."""
        chars = len(request.system.text) + sum(len(m.content.text) for m in request.messages)
        tokens = LlmUsage(
            model=request.model,
            input_tokens=chars // CHARS_PER_TOKEN + 1,
            output_tokens=request.max_tokens,
        )
        if self.free:
            return Decimal(0)
        return max(self.price(request.model).cost(tokens), UNKNOWN_MODEL.cost(tokens))

    async def complete(self, request: LlmRequest) -> LlmResponse:
        if self.spent_usd + self.worst_case(request) > self.cap_usd:
            self.capped = True
            msg = f"eval cap of US$ {self.cap_usd} reached (spent US$ {self.spent_usd:.4f})"
            raise EvalBudgetExceededError(msg)
        self.requests.append(request)
        response = await self.inner.complete(request)
        self.calls += 1
        for attempt in response.attempts:
            self.spent_usd += self.price(attempt.model).cost(attempt)
            self.input_tokens += attempt.input_tokens + attempt.cache_read_tokens
            self.output_tokens += attempt.output_tokens
        return response
