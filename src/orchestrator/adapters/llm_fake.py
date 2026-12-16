"""Scripted LLM for tests, CI and offline evals: no network, deterministic (ADR-0018)."""

from collections.abc import Callable

from orchestrator.domain.llm import LlmRequest, LlmResponse, LlmUsage

Script = Callable[[LlmRequest], str]


def _echo(request: LlmRequest) -> str:
    return f"[fake answer to {request.purpose}]"


class FakeLlm:
    """Answers with ``script(request)`` and reports one token per word.

    ``refuse`` makes every call end in a refusal; ``fail`` makes it raise. Requests are kept in
    ``requests`` so tests can assert what would have been sent.
    """

    def __init__(
        self,
        script: Script = _echo,
        *,
        refuse: bool = False,
        fail: Exception | None = None,
    ) -> None:
        self.script = script
        self.refuse = refuse
        self.fail = fail
        self.requests: list[LlmRequest] = []

    async def complete(self, request: LlmRequest) -> LlmResponse:
        self.requests.append(request)
        if self.fail is not None:
            raise self.fail
        prompt = [request.system.text, *(m.content.text for m in request.messages)]
        input_tokens = sum(len(part.split()) for part in prompt)
        if self.refuse:
            return LlmResponse(
                text="",
                stop_reason="refusal",
                model=request.model,
                attempts=(
                    LlmUsage(model=request.model, input_tokens=input_tokens, output_tokens=0),
                ),
                refusal_category="fake",
            )
        text = self.script(request)
        return LlmResponse(
            text=text,
            stop_reason="end_turn",
            model=request.model,
            attempts=(
                LlmUsage(
                    model=request.model,
                    input_tokens=input_tokens,
                    output_tokens=len(text.split()),
                ),
            ),
        )
