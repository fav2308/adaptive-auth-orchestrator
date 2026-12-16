"""Agent run and proposal facts: consistent, masked, limits (ADR-0019)."""

from datetime import timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError

from orchestrator.adapters.agent_store_memory import InMemoryAgentStore, check_proposals
from orchestrator.domain.agents import (
    AgentBudget,
    AgentProposal,
    AgentRun,
    AgentUsage,
    RunStatus,
    RunTrigger,
    describe_error,
)
from tests.factories import FIXED_NOW, make_context

RUN_ID = UUID("00000000-0000-4000-8000-00000000a001")


def make_run(**overrides: Any) -> AgentRun:
    data: dict[str, Any] = {
        "run_id": RUN_ID,
        "agent": "test-agent",
        "agent_version": "1",
        "context": make_context(),
        "trigger": RunTrigger.ON_DEMAND,
        "requested_by": "analyst-01",
        "started_at": FIXED_NOW,
        "finished_at": FIXED_NOW + timedelta(seconds=3),
        "status": RunStatus.COMPLETED,
        "budget": AgentBudget(),
        "usage": AgentUsage(),
    }
    data.update(overrides)
    return AgentRun(**data)


def make_proposal(**overrides: Any) -> AgentProposal:
    data: dict[str, Any] = {
        "proposal_id": UUID("00000000-0000-4000-8000-00000000b001"),
        "run_id": RUN_ID,
        "agent": "test-agent",
        "kind": "review_opinion",
        "summary": "looks legitimate",
        "payload": {"verdict": "legit"},
        "created_at": FIXED_NOW,
    }
    data.update(overrides)
    return AgentProposal(**data)


def test_usage_limits() -> None:
    budget = AgentBudget(max_llm_calls=2, max_tokens=100, max_cost_brl=Decimal("1"))
    assert AgentUsage().llm_limit(budget) is None
    assert AgentUsage(llm_calls=2).llm_limit(budget) == "max_llm_calls"
    assert AgentUsage(input_tokens=60, output_tokens=40).llm_limit(budget) == "max_tokens"
    assert AgentUsage(cost_brl=Decimal("1.0000")).llm_limit(budget) == "max_cost_brl"
    assert AgentUsage(tool_calls=20).tool_limit(AgentBudget()) == "max_tool_calls"
    assert AgentUsage(tool_calls=19).tool_limit(AgentBudget()) is None
    with pytest.raises(ValidationError):
        AgentBudget(max_cost_brl=0.5)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "overrides",
    [
        {"finished_at": FIXED_NOW - timedelta(seconds=1)},
        {"status": RunStatus.FAILED},
        {"error": "Boom"},
        {"subject_ref": "cliente 123.456.789-09"},
        {"requested_by": "ana@example.com"},
        {"status": RunStatus.FAILED, "error": "ValueError: phone (11) 98765-4321"},
    ],
)
def test_inconsistent_or_unmasked_run_is_rejected(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        make_run(**overrides)


@pytest.mark.parametrize(
    "overrides",
    [
        {"summary": "CPF 123.456.789-09"},
        {"payload": {"contact": {"email": "ana@example.com"}}},
        {"subject_ref": "12.345.678/0001-95"},
        {"summary": ""},
    ],
)
def test_proposal_with_personal_data_is_rejected(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        make_proposal(**overrides)


def test_pseudonymous_ids_amounts_and_dates_are_kept() -> None:
    proposal = make_proposal(
        subject_ref="00000000-0000-4000-8000-000000000001",
        payload={"subject_id": "subj-synthetic-0001", "value_brl": "1500.0000", "at": "2026-12-15"},
    )
    assert proposal.payload["subject_id"] == "subj-synthetic-0001"


def test_describe_error_masks_and_truncates() -> None:
    assert describe_error(ValueError()) == "ValueError"
    assert describe_error(ValueError("CPF 123.456.789-09")) == "ValueError: CPF [CPF_1]"
    assert len(describe_error(RuntimeError("x" * 1000))) == 300


def test_proposals_must_belong_to_a_completed_run() -> None:
    run = make_run()
    check_proposals(run, [make_proposal()])
    with pytest.raises(ValueError, match="belong"):
        check_proposals(run, [make_proposal(run_id=UUID(int=7))])
    with pytest.raises(ValueError, match="belong"):
        check_proposals(run, [make_proposal(agent="other")])
    failed = make_run(status=RunStatus.FAILED, error="Boom")
    with pytest.raises(ValueError, match="completed"):
        check_proposals(failed, [make_proposal()])


async def test_memory_store_rejects_duplicate_proposal_ids() -> None:
    store = InMemoryAgentStore()
    proposal = make_proposal()
    with pytest.raises(Exception, match="duplicate proposal"):
        await store.record(make_run(), [proposal, proposal])
    assert await store.run(RUN_ID) is None


async def test_memory_store_latest_proposal() -> None:
    store = InMemoryAgentStore()
    proposal = make_proposal(subject_ref="evt-1")
    await store.record(make_run(), [proposal])
    assert await store.latest_proposal("test-agent", "review_opinion", "evt-1") == proposal
    assert await store.latest_proposal("test-agent", "review_opinion", "evt-2") is None
