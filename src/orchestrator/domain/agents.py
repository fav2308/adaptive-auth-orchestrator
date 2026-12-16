"""Agent runs and proposals (Phase 3, ADR-0019). Out of the decision path (ADR-0002).

An agent run reads (lake, recorded decisions), calls the LLM through the gateway and ends in
zero or more **proposals**. A proposal changes nothing by itself: acting on it needs a human
(``approved_by``) in a later step. Runs and proposals are append-only facts and hold masked
data only: a proposal with personal data in it cannot be built.
"""

import json
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, JsonValue, StringConstraints, model_validator

from orchestrator.domain.context import ConsumptionContext
from orchestrator.domain.pii import find_pii, mask
from orchestrator.domain.primitives import BRL, FROZEN, Identifier, VersionLabel

#: What a run or proposal is about (an event id, a policy version, a cluster...): no PII.
SubjectRef = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]

_MAX_ERROR_CHARS = 300


class RunStatus(StrEnum):
    COMPLETED = "completed"
    #: A per-run limit (LLM calls, tokens, cost, tool calls) stopped the run.
    BUDGET_EXCEEDED = "budget_exceeded"
    #: The model declined, also after the server-side fallback.
    REFUSED = "refused"
    FAILED = "failed"


class RunTrigger(StrEnum):
    #: Asked for by a consumer (billed to it).
    ON_DEMAND = "on_demand"
    #: Started by a schedule (billed to the internal ``risk-platform`` consumer).
    SCHEDULED = "scheduled"


class AgentBudget(BaseModel):
    """Per-run limits. Checked before every LLM or tool call: a run can overshoot the token
    or cost limit by at most the one call that crossed it, never start another."""

    model_config = FROZEN

    max_llm_calls: int = Field(default=5, ge=1, le=100)
    #: Input + output tokens of every attempt of every call.
    max_tokens: int = Field(default=100_000, ge=1, le=5_000_000)
    max_cost_brl: BRL = Decimal("5.0000")
    max_tool_calls: int = Field(default=20, ge=0, le=500)
    #: LangGraph super-steps (recursion limit), so a looping graph ends.
    max_graph_steps: int = Field(default=25, ge=1, le=200)


class AgentUsage(BaseModel):
    model_config = FROZEN

    llm_calls: int = Field(default=0, ge=0)
    tool_calls: int = Field(default=0, ge=0)
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    cost_brl: BRL = Decimal("0.0000")

    @property
    def tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    def llm_limit(self, budget: AgentBudget) -> str | None:
        """The limit that forbids another LLM call, if any."""
        if self.llm_calls >= budget.max_llm_calls:
            return "max_llm_calls"
        if self.tokens >= budget.max_tokens:
            return "max_tokens"
        if self.cost_brl >= budget.max_cost_brl:
            return "max_cost_brl"
        return None

    def tool_limit(self, budget: AgentBudget) -> str | None:
        return "max_tool_calls" if self.tool_calls >= budget.max_tool_calls else None


class AgentStep(BaseModel):
    """One LLM or tool call of a run: names, sizes, tokens and cost, never text."""

    model_config = FROZEN

    seq: int = Field(ge=1)
    kind: Literal["llm", "tool"]
    #: The request's ``purpose`` or the tool's name.
    name: Identifier
    ok: bool
    detail: dict[str, JsonValue] = Field(default_factory=dict)


class AgentRun(BaseModel):
    """A finished run, written once when it ends (append-only)."""

    model_config = FROZEN

    run_id: UUID
    agent: Identifier
    agent_version: VersionLabel
    context: ConsumptionContext
    trigger: RunTrigger
    requested_by: Identifier
    subject_ref: SubjectRef | None = None
    started_at: datetime
    finished_at: datetime
    status: RunStatus
    #: Exception type and a masked, truncated message.
    error: str | None = None
    budget: AgentBudget
    usage: AgentUsage
    steps: tuple[AgentStep, ...] = ()

    @model_validator(mode="after")
    def _consistent(self) -> "AgentRun":
        if self.finished_at < self.started_at:
            msg = "finished_at is before started_at"
            raise ValueError(msg)
        if (self.status is RunStatus.COMPLETED) != (self.error is None):
            msg = "a completed run has no error, any other status has one"
            raise ValueError(msg)
        _reject_pii(
            "run", self.model_dump(mode="json", include={"requested_by", "subject_ref", "error"})
        )
        return self


class AgentProposal(BaseModel):
    """Something an agent suggests a human do. It changes nothing by itself."""

    model_config = FROZEN

    proposal_id: UUID
    run_id: UUID
    agent: Identifier
    #: What is proposed (``explanation``, ``review_opinion``, ``policy_draft``...).
    kind: Identifier
    subject_ref: SubjectRef | None = None
    summary: str = Field(min_length=1, max_length=4000)
    payload: dict[str, JsonValue] = Field(default_factory=dict)
    created_at: datetime

    @model_validator(mode="after")
    def _masked(self) -> "AgentProposal":
        _reject_pii(
            "proposal",
            self.model_dump(mode="json", include={"subject_ref", "summary", "payload"}),
        )
        return self


def describe_error(exc: BaseException) -> str:
    """What a run keeps of an exception: its type and a masked, truncated message."""
    text = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
    return mask(text).text[:_MAX_ERROR_CHARS]


def _reject_pii(what: str, data: JsonValue) -> None:
    found = find_pii(json.dumps(data, ensure_ascii=False, sort_keys=True))
    if found:
        kinds = ", ".join(sorted({kind for kind, _ in found}))
        msg = f"{what} contains personal data ({kinds}): mask it before recording"
        raise ValueError(msg)
