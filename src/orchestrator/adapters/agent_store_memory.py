"""In-memory agent store over the in-memory audit log (tests and the in-memory app)."""

import asyncio
from collections.abc import Sequence
from uuid import UUID

from pydantic import JsonValue

from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
from orchestrator.domain.agents import AgentProposal, AgentRun, RunStatus
from orchestrator.domain.audit import AuditEntry, DuplicateEntryError

AUDIT_TYPE = "agent_run"


def run_audit_payload(run: AgentRun, proposals: Sequence[AgentProposal]) -> dict[str, JsonValue]:
    """What the hash-chained audit keeps of a run (the full run is in the store)."""
    return {
        "run_id": str(run.run_id),
        "agent": run.agent,
        "agent_version": run.agent_version,
        "context": run.context.model_dump(mode="json"),
        "trigger": run.trigger.value,
        "requested_by": run.requested_by,
        "subject_ref": run.subject_ref,
        "status": run.status.value,
        "error": run.error,
        "usage": run.usage.model_dump(mode="json"),
        "proposal_ids": [str(p.proposal_id) for p in proposals],
        "proposal_kinds": list[JsonValue](sorted({p.kind for p in proposals})),
    }


class InMemoryAgentStore:
    def __init__(self, audit: InMemoryAuditLog | None = None) -> None:
        self.audit = audit or InMemoryAuditLog()
        self._runs: dict[UUID, AgentRun] = {}
        self._proposals: dict[UUID, AgentProposal] = {}
        self._lock = asyncio.Lock()

    async def record(self, run: AgentRun, proposals: Sequence[AgentProposal]) -> AuditEntry:
        check_proposals(run, proposals)
        async with self._lock:
            ids = [p.proposal_id for p in proposals]
            if run.run_id in self._runs or any(i in self._proposals for i in ids):
                msg = f"agent run {run.run_id} or one of its proposals is already recorded"
                raise DuplicateEntryError(msg)
            if len(set(ids)) != len(ids):
                msg = "duplicate proposal id in one run"
                raise DuplicateEntryError(msg)
            entry = await self.audit.append(
                audit_id=run.run_id,
                type=AUDIT_TYPE,
                event_id=run.run_id,
                payload=run_audit_payload(run, proposals),
                timestamp=run.finished_at,
            )
            self._runs[run.run_id] = run
            self._proposals.update((p.proposal_id, p) for p in proposals)
        return entry

    async def run(self, run_id: UUID) -> AgentRun | None:
        return self._runs.get(run_id)

    async def proposals(self, run_id: UUID) -> tuple[AgentProposal, ...]:
        return tuple(
            sorted(
                (p for p in self._proposals.values() if p.run_id == run_id),
                key=lambda p: (p.created_at, str(p.proposal_id)),
            )
        )

    async def latest_proposal(
        self, agent: str, kind: str, subject_ref: str
    ) -> AgentProposal | None:
        found = [
            p
            for p in self._proposals.values()
            if (p.agent, p.kind, p.subject_ref) == (agent, kind, subject_ref)
        ]
        return max(found, key=lambda p: (p.created_at, str(p.proposal_id)), default=None)

    async def recent_runs(self, limit: int = 50, agent: str | None = None) -> tuple[AgentRun, ...]:
        runs = [r for r in self._runs.values() if agent is None or r.agent == agent]
        runs.sort(key=lambda r: (r.finished_at, str(r.run_id)), reverse=True)
        return tuple(runs[:limit])


def check_proposals(run: AgentRun, proposals: Sequence[AgentProposal]) -> None:
    """Proposals belong to the run, and only a completed run has any."""
    if any(p.run_id != run.run_id or p.agent != run.agent for p in proposals):
        msg = "every proposal must belong to the recorded run"
        raise ValueError(msg)
    if proposals and run.status is not RunStatus.COMPLETED:
        msg = "only a completed run records proposals"
        raise ValueError(msg)
