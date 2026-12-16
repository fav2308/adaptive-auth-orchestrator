"""LLM adapters without network: the fake, and the SDK adapter against a stub client."""

from types import SimpleNamespace
from typing import Any

import anthropic
import httpx
import pytest

from orchestrator.adapters.llm_anthropic import FALLBACK_BETA, AnthropicLlm
from orchestrator.adapters.llm_fake import FakeLlm
from orchestrator.domain.llm import LlmMessage, LlmRequest
from orchestrator.domain.pii import mask
from orchestrator.ports.llm import LlmClient, LlmUnavailableError

REQUEST = LlmRequest(
    purpose="test",
    system=mask("You explain."),
    messages=(
        LlmMessage(role="user", content=mask("why step up?")),
        LlmMessage(role="assistant", content=mask("because")),
        LlmMessage(role="user", content=mask("more")),
    ),
    effort="low",
)


async def test_fake_answers_refuses_and_fails() -> None:
    fake = FakeLlm(lambda r: f"answer for {r.purpose}")
    client: LlmClient = fake
    response = await client.complete(REQUEST)
    assert response.text == "answer for test"
    assert response.attempts[0].input_tokens == 7
    assert response.attempts[0].output_tokens == 3
    assert fake.requests == [REQUEST]
    refused = await FakeLlm(refuse=True).complete(REQUEST)
    assert refused.refused
    assert refused.text == ""
    with pytest.raises(LlmUnavailableError):
        await FakeLlm(fail=LlmUnavailableError("down")).complete(REQUEST)
    assert (await FakeLlm().complete(REQUEST)).text == "[fake answer to test]"


class _Messages:
    def __init__(self, result: Any) -> None:
        self.result = result
        self.calls: list[dict[str, Any]] = []

    async def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def _stub(result: Any) -> tuple[Any, _Messages]:
    messages = _Messages(result)
    return SimpleNamespace(beta=SimpleNamespace(messages=messages)), messages


def _usage(model: str | None = None, **tokens: int) -> SimpleNamespace:
    data = {
        "input_tokens": 0,
        "output_tokens": 0,
        "cache_read_input_tokens": None,
        "cache_creation_input_tokens": None,
        **tokens,
    }
    if model:
        data["model"] = model
        data["type"] = "message"
    return SimpleNamespace(**data)


async def test_request_uses_adaptive_thinking_effort_and_default_fallback() -> None:
    message = SimpleNamespace(
        content=[
            SimpleNamespace(type="thinking", thinking=""),
            SimpleNamespace(type="text", text="Because "),
            SimpleNamespace(type="text", text="the device is shared."),
        ],
        stop_reason="end_turn",
        model="claude-opus-5-5",
        usage=SimpleNamespace(**vars(_usage(input_tokens=120, output_tokens=40)), iterations=None),
        stop_details=None,
    )
    client, messages = _stub(message)
    response = await AnthropicLlm(client).complete(REQUEST)
    (call,) = messages.calls
    assert call["model"] == "claude-opus-5-5"
    assert call["thinking"] == {"type": "adaptive"}
    assert call["output_config"] == {"effort": "low"}
    assert call["betas"] == [FALLBACK_BETA]
    assert call["fallbacks"] == "default"
    assert call["system"] == "You explain."
    assert [m["role"] for m in call["messages"]] == ["user", "assistant", "user"]
    assert response.text == "Because the device is shared."
    assert response.attempts[0].input_tokens == 120
    assert response.attempts[0].cache_read_tokens == 0


async def test_fallback_iterations_become_attempts_and_refusal_is_kept() -> None:
    message = SimpleNamespace(
        content=[],
        stop_reason="refusal",
        model="claude-opus-4-8",
        usage=SimpleNamespace(
            **vars(_usage(input_tokens=1, output_tokens=1)),
            iterations=[
                _usage("claude-opus-5-5", input_tokens=500, output_tokens=0),
                _usage(
                    "claude-opus-4-8", input_tokens=500, output_tokens=0, cache_read_input_tokens=9
                ),
                SimpleNamespace(type="compaction"),  # no model: not a billable attempt here
            ],
        ),
        stop_details=SimpleNamespace(category="cyber"),
    )
    client, _ = _stub(message)
    response = await AnthropicLlm(client).complete(REQUEST)
    assert [a.model for a in response.attempts] == ["claude-opus-5-5", "claude-opus-4-8"]
    assert response.attempts[1].cache_read_tokens == 9
    assert response.refused
    assert response.refusal_category == "cyber"
    assert response.fallback_used


async def test_sdk_errors_become_unavailable() -> None:
    error = anthropic.APIConnectionError(request=httpx.Request("POST", "https://api.invalid"))
    client, _ = _stub(error)
    with pytest.raises(LlmUnavailableError, match="APIConnectionError"):
        await AnthropicLlm(client).complete(REQUEST)


def test_default_client_needs_no_key_to_build(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "placeholder-not-a-key")
    assert isinstance(AnthropicLlm(timeout_s=5)._client, anthropic.AsyncAnthropic)
