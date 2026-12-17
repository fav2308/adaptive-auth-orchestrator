"""Keeps traces in a list: tests and local debugging."""

from orchestrator.ports.llm_tracer import LlmTrace


class InMemoryLlmTracer:
    def __init__(self, fail: Exception | None = None) -> None:
        self.traces: list[LlmTrace] = []
        self.fail = fail

    async def record(self, trace: LlmTrace) -> None:
        if self.fail is not None:
            raise self.fail
        self.traces.append(trace)
