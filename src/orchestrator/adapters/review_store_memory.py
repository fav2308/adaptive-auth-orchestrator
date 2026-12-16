"""In-memory review store over the in-memory audit log (tests)."""

import asyncio
from uuid import UUID

from pydantic import JsonValue

from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
from orchestrator.domain.audit import AuditEntry, DuplicateEntryError
from orchestrator.domain.review import ReviewVerdict

AUDIT_TYPE = "review_verdict"
DECISION = "decision"
MANUAL_REVIEW = "manual_review"


def verdict_audit_payload(verdict: ReviewVerdict) -> dict[str, JsonValue]:
    data: dict[str, JsonValue] = verdict.model_dump(mode="json")
    data["agreed_with_agent"] = verdict.agreed_with_agent
    return data


def is_manual_review(entry: AuditEntry) -> bool:
    decision = entry.payload.get("decision")
    return (
        entry.type == DECISION
        and isinstance(decision, dict)
        and decision.get("outcome") == MANUAL_REVIEW
    )


class InMemoryReviewStore:
    def __init__(self, audit: InMemoryAuditLog) -> None:
        self.audit = audit
        self._verdicts: dict[UUID, ReviewVerdict] = {}
        self._lock = asyncio.Lock()

    async def pending(self, limit: int = 50) -> tuple[AuditEntry, ...]:
        entries = await self.audit.read(1, 1_000_000)
        waiting = [e for e in entries if is_manual_review(e) and e.audit_id not in self._verdicts]
        return tuple(waiting[:limit])

    async def verdict_for(self, decision_audit_id: UUID) -> ReviewVerdict | None:
        return self._verdicts.get(decision_audit_id)

    async def record(self, verdict: ReviewVerdict) -> AuditEntry:
        async with self._lock:
            if verdict.decision_audit_id in self._verdicts:
                msg = f"decision {verdict.decision_audit_id} already has a verdict"
                raise DuplicateEntryError(msg)
            entry = await self.audit.append(
                audit_id=verdict.verdict_id,
                type=AUDIT_TYPE,
                event_id=verdict.event_id,
                payload=verdict_audit_payload(verdict),
                timestamp=verdict.decided_at,
            )
            self._verdicts[verdict.decision_audit_id] = verdict
        return entry
