"""Claude through the official ``anthropic`` SDK (ADR-0018). Local use only.

Credentials come from the environment the SDK reads (``ant auth login`` or
``ANTHROPIC_API_KEY``); none are stored in the repository. CI and tests use ``FakeLlm``.

Every request uses adaptive thinking, an explicit effort, and the server-side refusal fallback
(``fallbacks="default"``, beta ``server-side-fallback-2026-07-01``): when the model declines,
the API re-runs the request on the recommended model inside the same call. Each attempt's usage
is returned so the gateway bills it at its own model's price.
"""

from typing import Any

import anthropic
from anthropic.types.beta import (
    BetaAssistantMessageParam,
    BetaMessageParam,
    BetaOutputConfigParam,
    BetaThinkingConfigAdaptiveParam,
    BetaUserMessageParam,
)

from orchestrator.domain.llm import LlmMessage, LlmRequest, LlmResponse, LlmUsage
from orchestrator.ports.llm import LlmUnavailableError

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicLlm:
    def __init__(
        self,
        client: anthropic.AsyncAnthropic | None = None,
        *,
        timeout_s: float = 120.0,
        max_retries: int = 2,
    ) -> None:
        self._client = client or anthropic.AsyncAnthropic(
            timeout=timeout_s, max_retries=max_retries
        )

    async def complete(self, request: LlmRequest) -> LlmResponse:
        messages = [_message(m) for m in request.messages]
        thinking: BetaThinkingConfigAdaptiveParam = {"type": "adaptive"}
        output_config: BetaOutputConfigParam = {"effort": request.effort}
        try:
            message = await self._client.beta.messages.create(
                model=request.model,
                max_tokens=request.max_tokens,
                system=request.system.text,
                messages=messages,
                thinking=thinking,
                output_config=output_config,
                betas=[FALLBACK_BETA],
                fallbacks="default",
            )
        except anthropic.APIError as exc:
            msg = f"LLM call failed: {type(exc).__name__}"
            raise LlmUnavailableError(msg) from exc
        return to_response(message)


def _message(message: LlmMessage) -> BetaMessageParam:
    if message.role == "assistant":
        return BetaAssistantMessageParam(role="assistant", content=message.content.text)
    return BetaUserMessageParam(role="user", content=message.content.text)


def to_response(message: Any) -> LlmResponse:
    """Map an SDK message to the domain response (text blocks only; thinking is dropped)."""
    text = "".join(block.text for block in message.content if block.type == "text")
    usage = message.usage
    attempts = tuple(
        _usage(entry, entry.model)
        for entry in (usage.iterations or ())
        if getattr(entry, "model", None) and hasattr(entry, "output_tokens")
    ) or (_usage(usage, message.model),)
    stop_details = getattr(message, "stop_details", None)
    return LlmResponse(
        text=text,
        stop_reason=message.stop_reason or "unknown",
        model=message.model,
        attempts=attempts,
        refusal_category=getattr(stop_details, "category", None),
    )


def _usage(usage: Any, model: str) -> LlmUsage:
    return LlmUsage(
        model=model,
        input_tokens=usage.input_tokens or 0,
        output_tokens=usage.output_tokens or 0,
        cache_read_tokens=usage.cache_read_input_tokens or 0,
        cache_write_tokens=usage.cache_creation_input_tokens or 0,
    )
