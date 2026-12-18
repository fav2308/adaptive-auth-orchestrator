"""The decision explorer of the dashboard (ADR-0045): search decisions, open one's trace.

Read-only over the append-only audit trail and cost ledger. For analysts and FinOps alike:
no subject or device identifier leaves this service.
"""

from dataclasses import dataclass
from uuid import UUID

from orchestrator.agents.explainer import DecisionNotFoundError
from orchestrator.domain.decision_search import (
    DEFAULT_LIMIT,
    DecisionPage,
    DecisionQuery,
    row,
)
from orchestrator.domain.decision_trace import DecisionTrace, build_trace
from orchestrator.ports.audit_log import AuditLog
from orchestrator.ports.cost_ledger import CostLedger

DECISION = "decision"


@dataclass(frozen=True)
class DecisionExplorer:
    audit: AuditLog
    costs: CostLedger

    async def search(
        self, query: DecisionQuery, *, before: int | None = None, limit: int = DEFAULT_LIMIT
    ) -> DecisionPage:
        # One more than asked says whether another page exists.
        entries = await self.audit.decisions(query, before=before, limit=limit + 1)
        page = entries[:limit]
        more = len(entries) > limit
        return DecisionPage(
            items=tuple(row(e) for e in page),
            limit=limit,
            next_before=page[-1].sequence if more and page else None,
        )

    async def trace(self, event_id: UUID) -> DecisionTrace:
        """The latest decision recorded for ``event_id``; ``DecisionNotFoundError`` if none."""
        decisions = [e for e in await self.audit.for_event(event_id) if e.type == DECISION]
        if not decisions:
            msg = f"no decision for event {event_id}"
            raise DecisionNotFoundError(msg)
        entry = max(decisions, key=lambda e: e.sequence)
        ids = entry.payload.get("cost_event_ids")
        cost_ids = [UUID(i) for i in ids if isinstance(i, str)] if isinstance(ids, list) else []
        events = await self.costs.by_ids(cost_ids) if cost_ids else ()
        return build_trace(entry.payload, entry.timestamp.isoformat(), events)
