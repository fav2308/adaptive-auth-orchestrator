"""Agent runs and proposals in Postgres: atomic with the audit, append-only (ADR-0019)."""

from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from orchestrator.adapters.agent_store_postgres import PostgresAgentStore
from orchestrator.adapters.consumer_registry_memory import synthetic_registry
from orchestrator.adapters.llm_fake import FakeLlm
from orchestrator.adapters.postgres_store import (
    PostgresAuditLog,
    PostgresCostLedger,
    PostgresDecisionJournal,
)
from orchestrator.adapters.price_catalog_memory import synthetic_price_catalog
from orchestrator.agents.runtime import AgentRunner
from orchestrator.agents.tools import AgentTool
from orchestrator.application.llm_gateway import LlmGateway
from orchestrator.domain.agents import RunStatus
from orchestrator.domain.audit import DuplicateEntryError, verify_chain
from tests.unit.agents.test_runtime import RISK, EvidenceAgent, _lookup, _verdict
from tests.unit.domain.test_agents import make_proposal, make_run

pytestmark = pytest.mark.integration


def _runner(engine: AsyncEngine, fake: FakeLlm) -> tuple[AgentRunner, PostgresAgentStore]:
    store = PostgresAgentStore(engine)
    gateway = LlmGateway(
        client=fake,
        consumers=synthetic_registry(),
        prices=synthetic_price_catalog(),
        journal=PostgresDecisionJournal(engine),
    )
    tools = {"lookup": AgentTool("lookup", "event facts", _lookup)}
    return AgentRunner(gateway=gateway, store=store, tools=tools), store


async def test_run_proposals_costs_and_audit_persist(engine: AsyncEngine) -> None:
    runner, store = _runner(engine, FakeLlm(_verdict))
    outcome = await runner.run(
        EvidenceAgent(),
        RISK,
        {"event_id": "evt-1"},
        requested_by="analyst-01",
        subject_ref="evt-1",
    )
    run = outcome.run
    assert run.status is RunStatus.COMPLETED
    assert await store.run(run.run_id) == run
    assert await store.proposals(run.run_id) == outcome.proposals
    assert await store.recent_runs(agent="test-agent") == (run,)
    assert await store.recent_runs(agent="other") == ()
    costs = await PostgresCostLedger(engine).for_event(run.run_id)
    assert sum(c.cost_brl for c in costs) == run.usage.cost_brl
    audit = PostgresAuditLog(engine)
    entries = await audit.for_event(run.run_id)
    assert [e.type for e in entries] == ["llm_call", "agent_run"]
    payload: Any = entries[-1].payload
    assert payload["status"] == "completed"
    assert verify_chain(await audit.read())
    async with engine.connect() as conn:
        cost = await conn.scalar(text("SELECT cost_brl FROM agent_run"))
    assert cost == run.usage.cost_brl


async def test_failed_run_is_kept_without_proposals(engine: AsyncEngine) -> None:
    runner, store = _runner(engine, FakeLlm(refuse=True))
    outcome = await runner.run(EvidenceAgent(), RISK, {"event_id": "e"}, requested_by="x")
    stored = await store.run(outcome.run.run_id)
    assert stored is not None
    assert stored.status is RunStatus.REFUSED
    assert stored.error == outcome.run.error
    assert await store.proposals(outcome.run.run_id) == ()


async def test_record_is_atomic(engine: AsyncEngine) -> None:
    store = PostgresAgentStore(engine)
    proposal = make_proposal()
    with pytest.raises(DuplicateEntryError):
        await store.record(make_run(), [proposal, proposal])
    assert await store.recent_runs() == ()
    assert await PostgresAuditLog(engine).read() == ()
    await store.record(make_run(), [proposal])
    with pytest.raises(DuplicateEntryError):
        await store.record(make_run(), [])


@pytest.mark.parametrize(
    "statement", ["UPDATE {t} SET agent = 'x'", "DELETE FROM {t}", "TRUNCATE {t} CASCADE"]
)
@pytest.mark.parametrize("table", ["agent_run", "agent_proposal"])
async def test_database_enforces_append_only(
    engine: AsyncEngine, table: str, statement: str
) -> None:
    await PostgresAgentStore(engine).record(make_run(), [make_proposal()])
    with pytest.raises(DBAPIError, match="append-only"):
        async with engine.begin() as conn:
            await conn.execute(text(statement.format(t=table)))


async def test_latest_proposal_about_a_subject(engine: AsyncEngine) -> None:
    store = PostgresAgentStore(engine)
    assert await store.latest_proposal("test-agent", "review_opinion", "evt-1") is None
    proposal = make_proposal(subject_ref="evt-1")
    await store.record(make_run(), [proposal])
    assert await store.latest_proposal("test-agent", "review_opinion", "evt-1") == proposal
    assert await store.latest_proposal("other", "review_opinion", "evt-1") is None
    assert await store.latest_proposal("test-agent", "explanation", "evt-1") is None
