"""Port: a large language model, out of the decision path (ADR-0002, ADR-0018).

Adapters: the Anthropic API (real calls, local only) and a scripted fake (tests, CI, evals
without network). Callers go through ``LlmGateway``, which masks, meters and audits.
"""

from typing import Protocol

from orchestrator.domain.llm import LlmRequest, LlmResponse


class LlmUnavailableError(RuntimeError):
    """The model could not answer (network, timeout, provider error). Nothing is billed."""


class LlmClient(Protocol):
    async def complete(self, request: LlmRequest) -> LlmResponse:
        """One completion. Raises ``LlmUnavailableError`` when there is no answer."""
        ...
