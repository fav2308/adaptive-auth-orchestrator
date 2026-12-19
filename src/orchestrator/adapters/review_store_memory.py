"""In-memory review store over the in-memory audit log (tests).

Verdicts are read back from the audit log, so every store over the same log agrees (the
decision service's status reader and the review CLI, for instance).
"""

import asyncio
from datetime import datetime
from uuid import UUID

from pydantic import JsonValue

from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
from orchestrator.domain.audit import AuditEntry, DuplicateEntryError
from orchestrator.domain.pix_review import recorded_deadline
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


def _verdict(payload: dict[str, JsonValue]) -> ReviewVerdict:
    data = {k: v for k, v in payload.items() if k != "agreed_with_agent"}
    return ReviewVerdict.model_validate(data)


def _queue_key(entry: AuditEntry, now: datetime) -> tuple[int, datetime | None, int]:
    deadline = recorded_deadline(entry.payload)
    if deadline is not None and deadline > now:
        return (0, deadline, entry.sequence)
    return (1, None, entry.sequence)


class InMemoryReviewStore:
    def __init__(self, audit: InMemoryAuditLog) -> None:
        self.audit = audit
        self._lock = asyncio.Lock()

    async def _verdicts(self) -> dict[UUID, ReviewVerdict]:
        entries = await self.audit.read(1, 1_000_000)
        verdicts = (_verdict(e.payload) for e in entries if e.type == AUDIT_TYPE)
        return {v.decision_audit_id: v for v in verdicts}

    async def pending(self, limit: int = 50, now: datetime | None = None) -> tuple[AuditEntry, ...]:
        entries = await self.audit.read(1, 1_000_000)
        reviewed = await self._verdicts()
        waiting = [e for e in entries if is_manual_review(e) and e.audit_id not in reviewed]
        if now is not None:
            waiting.sort(key=lambda e: _queue_key(e, now))
        return tuple(waiting[:limit])

    async def verdicts(
        self, since: datetime, until: datetime, limit: int = 5000
    ) -> tuple[ReviewVerdict, ...]:
        found = sorted(
            (v for v in (await self._verdicts()).values() if since <= v.decided_at < until),
            key=lambda v: v.decided_at,
        )
        return tuple(found[:limit])

    async def verdict_for(self, decision_audit_id: UUID) -> ReviewVerdict | None:
        return (await self._verdicts()).get(decision_audit_id)

    async def record(self, verdict: ReviewVerdict) -> AuditEntry:
        async with self._lock:
            if verdict.decision_audit_id in await self._verdicts():
                msg = f"decision {verdict.decision_audit_id} already has a verdict"
                raise DuplicateEntryError(msg)
            entry = await self.audit.append(
                audit_id=verdict.verdict_id,
                type=AUDIT_TYPE,
                event_id=verdict.event_id,
                payload=verdict_audit_payload(verdict),
                timestamp=verdict.decided_at,
            )
        return entry
