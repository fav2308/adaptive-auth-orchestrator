"""Postgres agent store: run, proposals and audit entry in one transaction (ADR-0019)."""

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from orchestrator.adapters.agent_store_memory import AUDIT_TYPE, check_proposals, run_audit_payload
from orchestrator.adapters.postgres_store import _append_audit
from orchestrator.domain.agents import AgentProposal, AgentRun
from orchestrator.domain.audit import AuditEntry, DuplicateEntryError
from orchestrator.domain.context import ConsumptionContext
from orchestrator.infra.db import agent_proposal, agent_run


class PostgresAgentStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def record(self, run: AgentRun, proposals: Sequence[AgentProposal]) -> AuditEntry:
        check_proposals(run, proposals)
        try:
            async with self._engine.begin() as conn:
                await conn.execute(insert(agent_run).values(**_run_row(run)))
                if proposals:
                    await conn.execute(
                        insert(agent_proposal),
                        [p.model_dump(mode="python") for p in proposals],
                    )
                return await _append_audit(
                    conn,
                    audit_id=run.run_id,
                    audit_type=AUDIT_TYPE,
                    event_id=run.run_id,
                    payload=run_audit_payload(run, proposals),
                    timestamp=run.finished_at,
                )
        except IntegrityError as exc:
            raise DuplicateEntryError(str(exc.orig)) from exc

    async def run(self, run_id: UUID) -> AgentRun | None:
        async with self._engine.connect() as conn:
            row = (
                await conn.execute(select(agent_run).where(agent_run.c.run_id == run_id))
            ).first()
        return _run_from_row(row) if row else None

    async def proposals(self, run_id: UUID) -> tuple[AgentProposal, ...]:
        query = (
            select(agent_proposal)
            .where(agent_proposal.c.run_id == run_id)
            .order_by(agent_proposal.c.created_at, agent_proposal.c.proposal_id)
        )
        async with self._engine.connect() as conn:
            return tuple(
                AgentProposal.model_validate(dict(r._mapping)) for r in await conn.execute(query)
            )

    async def latest_proposal(
        self, agent: str, kind: str, subject_ref: str
    ) -> AgentProposal | None:
        query = (
            select(agent_proposal)
            .where(
                agent_proposal.c.subject_ref == subject_ref,
                agent_proposal.c.kind == kind,
                agent_proposal.c.agent == agent,
            )
            .order_by(agent_proposal.c.created_at.desc(), agent_proposal.c.proposal_id.desc())
            .limit(1)
        )
        async with self._engine.connect() as conn:
            row = (await conn.execute(query)).first()
        return AgentProposal.model_validate(dict(row._mapping)) if row else None

    async def recent_runs(self, limit: int = 50, agent: str | None = None) -> tuple[AgentRun, ...]:
        query = (
            select(agent_run)
            .order_by(agent_run.c.finished_at.desc(), agent_run.c.run_id.desc())
            .limit(limit)
        )
        if agent is not None:
            query = query.where(agent_run.c.agent == agent)
        async with self._engine.connect() as conn:
            return tuple(_run_from_row(r) for r in await conn.execute(query))


def _run_row(run: AgentRun) -> dict[str, Any]:
    data = run.model_dump(mode="json", exclude={"context", "started_at", "finished_at", "run_id"})
    return {
        **data,
        "run_id": run.run_id,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "consumer_id": run.context.consumer_id,
        "cost_center": run.context.cost_center,
        "business_unit": run.context.business_unit,
        "use_case": run.context.use_case.value,
        "cost_brl": run.usage.cost_brl,
    }


def _run_from_row(row: Any) -> AgentRun:
    data = dict(row._mapping)
    context = ConsumptionContext(
        consumer_id=data.pop("consumer_id"),
        cost_center=data.pop("cost_center"),
        business_unit=data.pop("business_unit"),
        use_case=data.pop("use_case"),
    )
    data.pop("cost_brl")
    return AgentRun.model_validate({**data, "context": context})
