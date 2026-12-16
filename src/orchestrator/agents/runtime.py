"""Agent runtime: runs a LangGraph graph under per-run limits and records it (ADR-0019).

An agent is a LangGraph graph built per run around an :class:`AgentSession`. Its nodes may
only:

* call the LLM through the gateway (``ask`` / ``ask_json``): consumer check, masking by type,
  metering and audit (ADR-0018), with the run's limits checked before every call;
* call read-only tools (``tool``);
* add proposals (``propose``), which change nothing until a human acts on them.

When the graph ends, for whatever reason, the run is written once, with its proposals and an
``agent_run`` audit entry (append-only). Proposals of a run that did not complete are dropped.
LLM costs of the run carry ``triggered_by_event_id = run_id``.
"""

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol, TypeVar
from uuid import UUID

from langgraph.errors import GraphRecursionError
from langgraph.graph.state import CompiledStateGraph
from pydantic import BaseModel, JsonValue, ValidationError

from orchestrator.agents.tools import AgentTool
from orchestrator.application.clock import Clock, IdFactory, new_id, utc_now
from orchestrator.application.llm_gateway import LlmGateway
from orchestrator.domain.agents import (
    AgentBudget,
    AgentProposal,
    AgentRun,
    AgentStep,
    AgentUsage,
    RunStatus,
    RunTrigger,
    describe_error,
)
from orchestrator.domain.consumer import validate_context
from orchestrator.domain.context import ConsumptionContext
from orchestrator.domain.llm import LlmRequest, LlmResponse
from orchestrator.domain.pii import MaskedText, mask
from orchestrator.ports.agent_store import AgentStore

M = TypeVar("M", bound=BaseModel)

_FENCE = re.compile(r"^```[a-zA-Z]*\s*|\s*```$")


class AgentBudgetExceededError(RuntimeError):
    """A per-run limit forbids another LLM or tool call."""

    def __init__(self, limit: str) -> None:
        super().__init__(f"run limit reached: {limit}")
        self.limit = limit


class AgentRefusedError(RuntimeError):
    """The model declined (after the server-side fallback, if any)."""


class AgentOutputError(ValueError):
    """The model's answer is not the structured output the agent asked for."""


class UnknownToolError(LookupError):
    pass


class Agent(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def version(self) -> str: ...

    @property
    def budget(self) -> AgentBudget:
        """Default limits of a run (a caller may pass others)."""
        ...

    def build(self, session: "AgentSession") -> CompiledStateGraph[Any, Any, Any, Any]:
        """The run's graph. Its nodes use ``session`` for every LLM and tool call."""
        ...


@dataclass
class AgentSession:
    """What one run's graph can do. Counts every call against the run's budget."""

    run_id: UUID
    agent: str
    context: ConsumptionContext
    budget: AgentBudget
    gateway: LlmGateway
    tools: Mapping[str, AgentTool]
    clock: Clock = utc_now
    id_factory: IdFactory = new_id
    usage: AgentUsage = field(default_factory=AgentUsage)
    steps: list[AgentStep] = field(default_factory=list)
    proposals: list[AgentProposal] = field(default_factory=list)

    async def ask(self, request: LlmRequest) -> LlmResponse:
        """Call the LLM. Raises ``AgentBudgetExceededError`` before the call if a limit is
        reached, and ``AgentRefusedError`` if the model declined."""
        limit = self.usage.llm_limit(self.budget)
        if limit:
            raise AgentBudgetExceededError(limit)
        remaining = self.budget.max_tokens - self.usage.tokens
        if request.max_tokens > remaining:
            request = request.model_copy(update={"max_tokens": remaining})
        detail: dict[str, JsonValue] = {
            "model": request.model,
            "effort": request.effort,
            "max_tokens": request.max_tokens,
        }
        try:
            metered = await self.gateway.complete_metered(
                self.context, request, about_event_id=self.run_id
            )
        except Exception as exc:
            self.usage = self.usage.model_copy(update={"llm_calls": self.usage.llm_calls + 1})
            self._step("llm", request.purpose, ok=False, detail={**detail, "error": _name(exc)})
            raise
        response = metered.response
        self.usage = self.usage.model_copy(
            update={
                "llm_calls": self.usage.llm_calls + 1,
                "input_tokens": self.usage.input_tokens
                + sum(
                    a.input_tokens + a.cache_read_tokens + a.cache_write_tokens
                    for a in response.attempts
                ),
                "output_tokens": self.usage.output_tokens
                + sum(a.output_tokens for a in response.attempts),
                "cost_brl": self.usage.cost_brl + metered.cost_brl,
            }
        )
        self._step(
            "llm",
            request.purpose,
            ok=not response.refused,
            detail={
                **detail,
                "answered_by": response.model,
                "stop_reason": response.stop_reason,
                "refusal_category": response.refusal_category,
                "fallback_used": response.fallback_used,
                "input_tokens": sum(a.input_tokens for a in response.attempts),
                "output_tokens": sum(a.output_tokens for a in response.attempts),
                "cost_brl": str(metered.cost_brl),
            },
        )
        if response.refused:
            msg = f"model declined ({response.refusal_category or 'no category'})"
            raise AgentRefusedError(msg)
        return response

    async def ask_json(self, request: LlmRequest, schema: type[M]) -> M:
        """Call the LLM and validate its answer as one JSON object of ``schema``."""
        response = await self.ask(request)
        text = _FENCE.sub("", response.text.strip())
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end < start:
            msg = f"answer has no JSON object for {schema.__name__}"
            raise AgentOutputError(msg)
        try:
            return schema.model_validate_json(text[start : end + 1])
        except ValidationError as exc:
            msg = f"answer does not match {schema.__name__}: {exc.error_count()} error(s)"
            raise AgentOutputError(msg) from exc

    async def tool(self, name: str, **args: Any) -> JsonValue:
        """Call a read-only tool. Raises ``AgentBudgetExceededError`` past the tool limit."""
        limit = self.usage.tool_limit(self.budget)
        if limit:
            raise AgentBudgetExceededError(limit)
        self.usage = self.usage.model_copy(update={"tool_calls": self.usage.tool_calls + 1})
        tool = self.tools.get(name)
        detail: dict[str, JsonValue] = {"args": list[JsonValue](sorted(args))}
        if tool is None:
            self._step("tool", name, ok=False, detail={**detail, "error": "UnknownToolError"})
            msg = f"unknown tool {name!r}; known: {', '.join(sorted(self.tools))}"
            raise UnknownToolError(msg)
        try:
            result = await tool.fn(**args)
        except Exception as exc:
            self._step("tool", name, ok=False, detail={**detail, "error": _name(exc)})
            raise
        size = len(result) if isinstance(result, list | dict) else 1
        self._step("tool", name, ok=True, detail={**detail, "result_items": size})
        return result

    def propose(
        self,
        kind: str,
        summary: str,
        payload: dict[str, JsonValue] | None = None,
        *,
        subject_ref: str | None = None,
    ) -> AgentProposal:
        """Add a proposal (kept only if the run completes). Personal data is rejected."""
        proposal = AgentProposal(
            proposal_id=self.id_factory(),
            run_id=self.run_id,
            agent=self.agent,
            kind=kind,
            subject_ref=subject_ref,
            summary=summary,
            payload=payload or {},
            created_at=self.clock(),
        )
        self.proposals.append(proposal)
        return proposal

    def _step(self, kind: str, name: str, *, ok: bool, detail: dict[str, JsonValue]) -> None:
        self.steps.append(
            AgentStep(seq=len(self.steps) + 1, kind=kind, name=name, ok=ok, detail=detail)
        )


def masked_json(value: JsonValue) -> MaskedText:
    """A tool result (or any JSON) as masked text for a prompt."""
    return mask(json.dumps(value, ensure_ascii=False, sort_keys=True, default=str))


@dataclass(frozen=True, slots=True)
class AgentOutcome:
    run: AgentRun
    proposals: tuple[AgentProposal, ...]
    #: The graph's final state (``None`` when it did not complete). Not persisted.
    state: Mapping[str, Any] | None


@dataclass
class AgentRunner:
    gateway: LlmGateway
    store: AgentStore
    tools: Mapping[str, AgentTool] = field(default_factory=dict)
    clock: Clock = utc_now
    id_factory: IdFactory = new_id

    async def run(
        self,
        agent: Agent,
        context: ConsumptionContext,
        inputs: Mapping[str, Any],
        *,
        requested_by: str,
        trigger: RunTrigger = RunTrigger.ON_DEMAND,
        subject_ref: str | None = None,
        budget: AgentBudget | None = None,
    ) -> AgentOutcome:
        """Run ``agent`` for ``context`` and record the run, whatever its outcome.

        Raises ``ConsumerRejectedError`` before anything runs. Errors inside the graph end the
        run (``failed``, ``budget_exceeded`` or ``refused``) and are recorded, not raised.
        """
        validate_context(context, await self.gateway.consumers.get(context.consumer_id))
        budget = budget or agent.budget
        session = AgentSession(
            run_id=self.id_factory(),
            agent=agent.name,
            context=context,
            budget=budget,
            gateway=self.gateway,
            tools=self.tools,
            clock=self.clock,
            id_factory=self.id_factory,
        )
        started = self.clock()
        state: Mapping[str, Any] | None = None
        status, error = RunStatus.COMPLETED, None
        try:
            graph = agent.build(session)
            state = await graph.ainvoke(
                dict(inputs), config={"recursion_limit": budget.max_graph_steps}
            )
        except (AgentBudgetExceededError, GraphRecursionError) as exc:
            status, error = RunStatus.BUDGET_EXCEEDED, describe_error(exc)
        except AgentRefusedError as exc:
            status, error = RunStatus.REFUSED, describe_error(exc)
        except Exception as exc:
            status, error = RunStatus.FAILED, describe_error(exc)
        proposals = tuple(session.proposals) if status is RunStatus.COMPLETED else ()
        run = AgentRun(
            run_id=session.run_id,
            agent=agent.name,
            agent_version=agent.version,
            context=context,
            trigger=trigger,
            requested_by=requested_by,
            subject_ref=subject_ref,
            started_at=started,
            finished_at=max(self.clock(), started),
            status=status,
            error=error,
            budget=budget,
            usage=session.usage,
            steps=tuple(session.steps),
        )
        await self.store.record(run, proposals)
        return AgentOutcome(
            run=run, proposals=proposals, state=state if status is RunStatus.COMPLETED else None
        )


def _name(exc: BaseException) -> str:
    return type(exc).__name__


__all__ = [
    "Agent",
    "AgentBudgetExceededError",
    "AgentOutcome",
    "AgentOutputError",
    "AgentRefusedError",
    "AgentRunner",
    "AgentSession",
    "UnknownToolError",
    "masked_json",
]
