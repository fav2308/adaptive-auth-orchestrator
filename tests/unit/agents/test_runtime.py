"""Agent runtime: LangGraph graph under per-run limits, recorded once, masked (ADR-0019)."""

import json
from decimal import Decimal
from typing import Any, TypedDict
from uuid import UUID

import pytest
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from pydantic import BaseModel, JsonValue

from orchestrator.adapters.agent_store_memory import AUDIT_TYPE, InMemoryAgentStore
from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
from orchestrator.adapters.consumer_registry_memory import synthetic_registry
from orchestrator.adapters.cost_ledger_memory import InMemoryCostLedger
from orchestrator.adapters.decision_journal_memory import InMemoryDecisionJournal
from orchestrator.adapters.llm_fake import FakeLlm
from orchestrator.adapters.price_catalog_memory import synthetic_price_catalog
from orchestrator.agents.runtime import (
    AgentOutputError,
    AgentRunner,
    AgentSession,
    UnknownToolError,
    masked_json,
)
from orchestrator.agents.tools import AgentTool
from orchestrator.application.llm_gateway import LlmGateway
from orchestrator.domain.agents import AgentBudget, RunStatus, RunTrigger
from orchestrator.domain.audit import DuplicateEntryError, verify_chain
from orchestrator.domain.enums import CostCategory, UseCase
from orchestrator.domain.errors import ConsumerRejectedError
from orchestrator.domain.llm import LlmMessage, LlmRequest
from orchestrator.domain.pii import mask
from orchestrator.ports.llm import LlmUnavailableError
from tests.factories import FIXED_NOW, make_context

RISK = make_context(
    consumer_id="risk-platform", cost_center="CC-9100", business_unit="risk", use_case=UseCase.PIX
)
RAW_CPF = "123.456.789-09"


class State(TypedDict, total=False):
    event_id: str
    evidence: JsonValue
    verdict: str


class Verdict(BaseModel):
    verdict: str
    confidence: float


def _request(text: str, **kw: Any) -> LlmRequest:
    return LlmRequest(
        purpose="test-agent",
        system=mask("Answer with JSON."),
        messages=(LlmMessage(role="user", content=mask(text)),),
        **kw,
    )


class EvidenceAgent:
    """gather (tool) -> judge (LLM, JSON) -> propose."""

    name = "test-agent"
    version = "1"

    def __init__(self, budget: AgentBudget | None = None, *, propose_raw: bool = False) -> None:
        self.budget = budget or AgentBudget()
        self.propose_raw = propose_raw

    def build(self, session: AgentSession) -> CompiledStateGraph[Any, Any, Any, Any]:
        async def gather(state: State) -> State:
            return {"evidence": await session.tool("lookup", event_id=state["event_id"])}

        async def judge(state: State) -> State:
            prompt = masked_json(state["evidence"]).text
            verdict = await session.ask_json(_request(prompt), Verdict)
            summary = f"CPF {RAW_CPF}" if self.propose_raw else f"verdict {verdict.verdict}"
            session.propose(
                "review_opinion",
                summary,
                {"verdict": verdict.verdict, "confidence": str(verdict.confidence)},
                subject_ref=state["event_id"],
            )
            return {"verdict": verdict.verdict}

        graph = StateGraph(State)
        graph.add_node("gather", gather)
        graph.add_node("judge", judge)
        graph.add_edge(START, "gather")
        graph.add_edge("gather", "judge")
        graph.add_edge("judge", END)
        return graph.compile()


class LoopAgent:
    """Asks the LLM until a limit stops it."""

    name = "loop-agent"
    version = "1"

    def __init__(self, budget: AgentBudget) -> None:
        self.budget = budget

    def build(self, session: AgentSession) -> CompiledStateGraph[Any, Any, Any, Any]:
        async def think(state: State) -> State:
            await session.ask(_request("again"))
            return {}

        graph = StateGraph(State)
        graph.add_node("think", think)
        graph.add_edge(START, "think")
        graph.add_edge("think", "think")
        return graph.compile()


async def _lookup(event_id: str) -> JsonValue:
    # A tool result may carry personal data: the agent masks it before any prompt.
    return {"event_id": event_id, "subject_cpf": RAW_CPF, "score": 72}


def _runner(fake: FakeLlm, **kw: Any) -> tuple[AgentRunner, InMemoryAgentStore, Any, Any]:
    audit, costs = InMemoryAuditLog(), InMemoryCostLedger()
    gateway = LlmGateway(
        client=fake,
        consumers=synthetic_registry(),
        prices=synthetic_price_catalog(),
        journal=InMemoryDecisionJournal(audit, costs),
        clock=lambda: FIXED_NOW,
    )
    store = InMemoryAgentStore(audit)
    tools = {"lookup": AgentTool("lookup", "event facts", _lookup)}
    runner = AgentRunner(
        gateway=gateway, store=store, tools=kw.pop("tools", tools), clock=lambda: FIXED_NOW, **kw
    )
    return runner, store, audit, costs


def _verdict(_r: LlmRequest) -> str:
    return '```json\n{"verdict": "legit", "confidence": 0.8}\n```'


async def test_completed_run_is_recorded_with_its_proposal_cost_and_audit() -> None:
    fake = FakeLlm(_verdict)
    runner, store, audit, costs = _runner(fake)
    outcome = await runner.run(
        EvidenceAgent(),
        RISK,
        {"event_id": "evt-1"},
        requested_by="analyst-01",
        subject_ref="evt-1",
    )
    run = outcome.run
    assert run.status is RunStatus.COMPLETED
    assert run.error is None
    assert run.trigger is RunTrigger.ON_DEMAND
    assert outcome.state is not None
    assert outcome.state["verdict"] == "legit"
    # The tool result reached the model masked.
    sent = fake.requests[0].messages[0].content.text
    assert RAW_CPF not in sent
    assert "[CPF_1]" in sent
    # Usage, steps (no text) and the cost billed to the run.
    assert run.usage.llm_calls == 1
    assert run.usage.tool_calls == 1
    assert [s.kind for s in run.steps] == ["tool", "llm"]
    assert run.steps[0].detail == {"args": ["event_id"], "result_items": 3}
    assert RAW_CPF not in json.dumps(run.model_dump(mode="json"))
    llm_costs = await costs.for_event(run.run_id)
    assert llm_costs
    assert {c.category for c in llm_costs} == {CostCategory.LLM}
    assert {c.context.cost_center for c in llm_costs} == {"CC-9100"}
    assert run.usage.cost_brl == sum((c.cost_brl for c in llm_costs), Decimal(0))
    assert run.usage.cost_brl > 0
    # Stored once, with its proposal and an audit entry chained after the LLM call's.
    assert await store.run(run.run_id) == run
    proposals = await store.proposals(run.run_id)
    assert proposals == outcome.proposals
    assert proposals[0].payload == {"verdict": "legit", "confidence": "0.8"}
    entries = await audit.for_event(run.run_id)
    assert [e.type for e in entries] == ["llm_call", AUDIT_TYPE]
    assert entries[-1].payload["proposal_ids"] == [str(proposals[0].proposal_id)]
    assert verify_chain(await audit.read())
    assert await store.recent_runs() == (run,)
    assert await store.recent_runs(agent="other") == ()


@pytest.mark.parametrize(
    ("budget", "limit", "calls"),
    [
        (AgentBudget(max_llm_calls=2), "max_llm_calls", 2),
        (AgentBudget(max_tokens=10), "max_tokens", 1),
        (AgentBudget(max_cost_brl=Decimal("0.0001")), "max_cost_brl", 1),
    ],
)
async def test_limits_stop_the_run_before_the_next_call(
    budget: AgentBudget, limit: str, calls: int
) -> None:
    fake = FakeLlm(lambda _r: "ok " * 20)
    runner, store, _, _ = _runner(fake)
    outcome = await runner.run(LoopAgent(budget), RISK, {}, requested_by="scheduler")
    assert outcome.run.status is RunStatus.BUDGET_EXCEEDED
    assert outcome.run.error == f"AgentBudgetExceededError: run limit reached: {limit}"
    assert len(fake.requests) == calls
    assert outcome.state is None
    assert await store.run(outcome.run.run_id) == outcome.run


async def test_max_tokens_of_a_call_is_capped_by_what_is_left() -> None:
    fake = FakeLlm(lambda _r: "ok")
    runner, _, _, _ = _runner(fake)
    await runner.run(
        LoopAgent(AgentBudget(max_llm_calls=1, max_tokens=500)), RISK, {}, requested_by="x"
    )
    assert fake.requests[0].max_tokens == 500


async def test_graph_step_limit_ends_a_looping_graph() -> None:
    fake = FakeLlm(lambda _r: "ok")
    runner, _, _, _ = _runner(fake)
    outcome = await runner.run(
        LoopAgent(AgentBudget(max_llm_calls=100, max_graph_steps=3)), RISK, {}, requested_by="x"
    )
    assert outcome.run.status is RunStatus.BUDGET_EXCEEDED
    assert outcome.run.error is not None
    assert outcome.run.error.startswith("GraphRecursionError")


async def test_tool_limit() -> None:
    runner, _, _, _ = _runner(FakeLlm(_verdict))
    outcome = await runner.run(
        EvidenceAgent(AgentBudget(max_tool_calls=0)), RISK, {"event_id": "e"}, requested_by="x"
    )
    assert outcome.run.status is RunStatus.BUDGET_EXCEEDED
    assert outcome.run.error == "AgentBudgetExceededError: run limit reached: max_tool_calls"


async def test_refusal_ends_the_run_without_proposals() -> None:
    runner, store, _, costs = _runner(FakeLlm(refuse=True))
    outcome = await runner.run(EvidenceAgent(), RISK, {"event_id": "e"}, requested_by="x")
    assert outcome.run.status is RunStatus.REFUSED
    assert outcome.proposals == ()
    assert await store.proposals(outcome.run.run_id) == ()
    # A refusal is answered, so it is billed (ADR-0018).
    assert await costs.for_event(outcome.run.run_id)
    assert outcome.run.steps[-1].ok is False
    assert outcome.run.steps[-1].detail["refusal_category"] == "fake"


@pytest.mark.parametrize(
    ("script", "error"),
    [
        (lambda _r: "no json here", "answer has no JSON object for Verdict"),
        (lambda _r: '{"verdict": "x"}', "answer does not match Verdict: 1 error(s)"),
    ],
)
async def test_bad_structured_output_fails_the_run(script: Any, error: str) -> None:
    runner, _, _, _ = _runner(FakeLlm(script))
    outcome = await runner.run(EvidenceAgent(), RISK, {"event_id": "e"}, requested_by="x")
    assert outcome.run.status is RunStatus.FAILED
    assert outcome.run.error == f"{AgentOutputError.__name__}: {error}"


async def test_llm_outage_fails_the_run_and_is_recorded() -> None:
    runner, store, _, costs = _runner(FakeLlm(fail=LlmUnavailableError("down")))
    outcome = await runner.run(EvidenceAgent(), RISK, {"event_id": "e"}, requested_by="x")
    assert outcome.run.status is RunStatus.FAILED
    assert outcome.run.error == "LlmUnavailableError: down"
    assert outcome.run.steps[-1].detail["error"] == "LlmUnavailableError"
    assert outcome.run.usage.llm_calls == 1
    assert await costs.for_event(outcome.run.run_id) == ()
    assert await store.run(outcome.run.run_id) is not None


async def test_unknown_or_failing_tool_fails_the_run() -> None:
    runner, _, _, _ = _runner(FakeLlm(_verdict), tools={})
    outcome = await runner.run(EvidenceAgent(), RISK, {"event_id": "e"}, requested_by="x")
    assert outcome.run.status is RunStatus.FAILED
    assert outcome.run.error is not None
    assert outcome.run.error.startswith(UnknownToolError.__name__)

    async def broken(event_id: str) -> JsonValue:
        raise ValueError(f"no event for CPF {RAW_CPF}")

    runner, _, _, _ = _runner(FakeLlm(_verdict), tools={"lookup": AgentTool("lookup", "", broken)})
    outcome = await runner.run(EvidenceAgent(), RISK, {"event_id": "e"}, requested_by="x")
    assert outcome.run.error == "ValueError: no event for CPF [CPF_1]"
    assert outcome.run.steps[0].detail["error"] == "ValueError"


async def test_proposal_with_personal_data_fails_the_run() -> None:
    runner, store, _, _ = _runner(FakeLlm(_verdict))
    outcome = await runner.run(
        EvidenceAgent(propose_raw=True), RISK, {"event_id": "e"}, requested_by="x"
    )
    assert outcome.run.status is RunStatus.FAILED
    assert outcome.run.error is not None
    assert "personal data (CPF)" in outcome.run.error
    assert RAW_CPF not in outcome.run.error
    assert await store.proposals(outcome.run.run_id) == ()


async def test_unregistered_consumer_is_rejected_before_anything_runs() -> None:
    fake = FakeLlm(_verdict)
    runner, store, _, _ = _runner(fake)
    with pytest.raises(ConsumerRejectedError):
        await runner.run(
            EvidenceAgent(),
            make_context(consumer_id="ghost"),
            {"event_id": "e"},
            requested_by="x",
        )
    assert fake.requests == []
    assert await store.recent_runs() == ()


async def test_scheduled_trigger_and_budget_override_are_recorded() -> None:
    runner, _, _, _ = _runner(FakeLlm(_verdict))
    budget = AgentBudget(max_llm_calls=3)
    outcome = await runner.run(
        EvidenceAgent(),
        RISK,
        {"event_id": "e"},
        requested_by="scheduler",
        trigger=RunTrigger.SCHEDULED,
        budget=budget,
    )
    assert outcome.run.trigger is RunTrigger.SCHEDULED
    assert outcome.run.budget == budget


async def test_a_run_is_recorded_only_once() -> None:
    runner, store, _, _ = _runner(FakeLlm(_verdict))
    outcome = await runner.run(EvidenceAgent(), RISK, {"event_id": "e"}, requested_by="x")
    with pytest.raises(DuplicateEntryError):
        await store.record(outcome.run, outcome.proposals)
    assert isinstance(outcome.run.run_id, UUID)
