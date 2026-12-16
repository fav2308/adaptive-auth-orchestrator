"""Port: append-only store of agent runs and their proposals (ADR-0019)."""

from collections.abc import Sequence
from typing import Protocol
from uuid import UUID

from orchestrator.domain.agents import AgentProposal, AgentRun
from orchestrator.domain.audit import AuditEntry


class AgentStore(Protocol):
    async def record(self, run: AgentRun, proposals: Sequence[AgentProposal]) -> AuditEntry:
        """Append the run, its proposals and an ``agent_run`` audit entry atomically.

        Raises ``DuplicateEntryError`` if the run or a proposal id is taken.
        """
        ...

    async def run(self, run_id: UUID) -> AgentRun | None: ...

    async def proposals(self, run_id: UUID) -> tuple[AgentProposal, ...]: ...

    async def latest_proposal(
        self, agent: str, kind: str, subject_ref: str
    ) -> AgentProposal | None:
        """The most recent proposal of ``agent`` of this kind about ``subject_ref``."""
        ...

    async def recent_runs(self, limit: int = 50, agent: str | None = None) -> tuple[AgentRun, ...]:
        """Most recently finished first, optionally of one agent."""
        ...
