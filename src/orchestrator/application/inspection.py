"""Read-only views over the append-only facts, for the local inspection page."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, JsonValue

from orchestrator.domain.audit import AuditEntry, verify_chain
from orchestrator.domain.cost import CostSummaryRow
from orchestrator.ports.audit_log import AuditLog
from orchestrator.ports.cost_ledger import CostLedger

DECISION_AUDIT_TYPE = "decision"
_VERIFY_PAGE = 1000


class DecisionView(BaseModel):
    sequence: int
    recorded_at: str
    event_id: str
    consumer_id: str
    cost_center: str
    use_case: str
    value_brl: str | None
    score: int | None
    confidence: float | None
    outcome: str | None
    required_assurance: int | None
    selected_factor: str | None
    reason_codes: list[str]
    enrichment_cost_brl: str | None
    estimated_total_cost_brl: str | None


class CostReport(BaseModel):
    rows: list[CostSummaryRow]
    total_brl: Decimal
    events: int


class ChainStatus(BaseModel):
    valid: bool
    entries: int


def _get(data: Any, *path: str) -> Any:
    for key in path:
        if not isinstance(data, dict):
            return None
        data = data.get(key)
    return data


def _view(entry: AuditEntry) -> DecisionView:
    p: dict[str, JsonValue] = entry.payload
    return DecisionView(
        sequence=entry.sequence,
        recorded_at=entry.timestamp.isoformat(),
        event_id=str(entry.event_id),
        consumer_id=_get(p, "event", "context", "consumer_id") or "?",
        cost_center=_get(p, "event", "context", "cost_center") or "?",
        use_case=_get(p, "event", "context", "use_case") or "?",
        value_brl=_get(p, "event", "value_brl"),
        score=_get(p, "assessment", "score"),
        confidence=_get(p, "assessment", "confidence"),
        outcome=_get(p, "decision", "outcome"),
        required_assurance=_get(p, "decision", "required_assurance"),
        selected_factor=_get(p, "decision", "selected_factor"),
        reason_codes=list(_get(p, "decision", "reason_codes") or []),
        enrichment_cost_brl=_get(p, "cost_estimate", "enrichment_cost_brl"),
        estimated_total_cost_brl=_get(p, "cost_estimate", "estimated_total_cost_brl"),
    )


@dataclass(frozen=True)
class InspectionService:
    audit: AuditLog
    costs: CostLedger

    async def recent_decisions(self, limit: int = 50) -> list[DecisionView]:
        entries = await self.audit.recent(limit=limit, type=DECISION_AUDIT_TYPE)
        return [_view(e) for e in entries]

    async def decision_detail(self, event_id: UUID) -> list[AuditEntry]:
        return list(await self.audit.for_event(event_id))

    async def cost_report(self) -> CostReport:
        rows = list(await self.costs.summary())
        return CostReport(
            rows=rows,
            total_brl=sum((r.total_brl for r in rows), Decimal(0)).quantize(Decimal("0.0001")),
            events=sum(r.events for r in rows),
        )

    async def verify_audit_chain(self) -> ChainStatus:
        """Re-verify the whole chain from the genesis, page by page."""
        entries: list[AuditEntry] = []
        sequence = 1
        while True:
            page = await self.audit.read(from_sequence=sequence, limit=_VERIFY_PAGE)
            entries.extend(page)
            if len(page) < _VERIFY_PAGE:
                break
            sequence += _VERIFY_PAGE
        return ChainStatus(valid=verify_chain(entries), entries=len(entries))
