"""In-memory append-only audit log with hash chain."""

import asyncio
from datetime import datetime
from itertools import islice
from uuid import UUID

from pydantic import JsonValue

from orchestrator.domain.audit import GENESIS_HASH, AuditEntry, DuplicateEntryError, entry_hash
from orchestrator.domain.decision_search import DecisionQuery, matches


class InMemoryAuditLog:
    def __init__(self) -> None:
        self._entries: list[AuditEntry] = []
        self._ids: set[UUID] = set()
        self._lock = asyncio.Lock()

    async def append(
        self,
        *,
        audit_id: UUID,
        type: str,
        event_id: UUID,
        payload: dict[str, JsonValue],
        timestamp: datetime,
    ) -> AuditEntry:
        async with self._lock:
            if audit_id in self._ids:
                msg = f"audit entry {audit_id} already exists"
                raise DuplicateEntryError(msg)
            sequence = len(self._entries) + 1
            hash_prev = self._entries[-1].hash if self._entries else GENESIS_HASH
            draft = AuditEntry.model_validate(
                {
                    "sequence": sequence,
                    "audit_id": audit_id,
                    "type": type,
                    "event_id": event_id,
                    "payload": payload,
                    "timestamp": timestamp,
                    "hash_prev": hash_prev,
                    "hash": GENESIS_HASH,
                }
            )
            entry = draft.model_copy(
                update={
                    "hash": entry_hash(
                        sequence=sequence,
                        audit_id=audit_id,
                        type=draft.type,
                        event_id=event_id,
                        payload=draft.payload,
                        timestamp=draft.timestamp,
                        hash_prev=hash_prev,
                    )
                }
            )
            self._entries.append(entry)
            self._ids.add(audit_id)
            return entry

    async def for_event(self, event_id: UUID) -> tuple[AuditEntry, ...]:
        return tuple(e for e in self._entries if e.event_id == event_id)

    async def read(self, from_sequence: int = 1, limit: int = 1000) -> tuple[AuditEntry, ...]:
        start = max(from_sequence, 1) - 1
        return tuple(self._entries[start : start + limit])

    async def recent(self, limit: int = 50, type: str | None = None) -> tuple[AuditEntry, ...]:
        matching = [e for e in reversed(self._entries) if type is None or e.type == type]
        return tuple(matching[:limit])

    async def for_subject(
        self, subject_id: str, *, type: str = "decision", limit: int = 50
    ) -> tuple[AuditEntry, ...]:
        matching = [
            e for e in reversed(self._entries) if e.type == type and _subject(e) == subject_id
        ]
        return tuple(matching[:limit])

    async def decisions(
        self, query: DecisionQuery, *, before: int | None = None, limit: int = 50
    ) -> tuple[AuditEntry, ...]:
        matching = (
            e
            for e in reversed(self._entries)
            if e.type == "decision"
            and (before is None or e.sequence < before)
            and matches(query, e)
        )
        return tuple(islice(matching, limit))

    async def outcome_counts(self, since: datetime, until: datetime) -> dict[str, int]:
        counts: dict[str, int] = {}
        for e in self._entries:
            decision = e.payload.get("decision")
            if e.type == "decision" and since <= e.timestamp < until and isinstance(decision, dict):
                outcome = str(decision.get("outcome"))
                counts[outcome] = counts.get(outcome, 0) + 1
        return counts

    async def passed_challenges(self, since: datetime, until: datetime) -> int:
        return sum(1 for e in self._entries if since <= e.timestamp < until and _passed(e))


def _subject(entry: AuditEntry) -> object:
    event = entry.payload.get("event")
    return event.get("subject_id") if isinstance(event, dict) else None


def _passed(entry: AuditEntry) -> bool:
    """A ``challenge_*`` entry that moved its challenge from pending to passed."""
    return (
        entry.type.startswith("challenge_")
        and entry.payload.get("status_before") == "pending"
        and entry.payload.get("status_after") == "passed"
    )
