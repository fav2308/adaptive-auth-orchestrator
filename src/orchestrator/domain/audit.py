"""Append-only, hash-chained audit trail (FR-7, CLAUDE.md rule 5).

Each entry stores the hash of the previous one, so any later edit or deletion of a stored
entry breaks the chain and is detected by ``verify_chain``.
"""

import hashlib
import json
from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field, JsonValue

from orchestrator.domain.primitives import FROZEN, Identifier

GENESIS_HASH = "0" * 64


class AuditEntry(BaseModel):
    model_config = FROZEN

    sequence: int = Field(ge=1)
    audit_id: UUID
    type: Identifier
    event_id: UUID
    payload: dict[str, JsonValue]
    timestamp: AwareDatetime
    hash_prev: str = Field(pattern=r"^[0-9a-f]{64}$")
    hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class DuplicateEntryError(ValueError):
    """An append-only store received an id it already holds. Nothing was written."""


def entry_hash(
    *,
    sequence: int,
    audit_id: UUID,
    type: str,
    event_id: UUID,
    payload: dict[str, JsonValue],
    timestamp: datetime,
    hash_prev: str,
) -> str:
    """Hash an entry. The timestamp is normalized to UTC so storage round-trips keep it."""
    canonical = json.dumps(
        {
            "sequence": sequence,
            "audit_id": str(audit_id),
            "type": type,
            "event_id": str(event_id),
            "payload": payload,
            "timestamp": timestamp.astimezone(UTC).isoformat(),
            "hash_prev": hash_prev,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def _expected_hash(entry: AuditEntry) -> str:
    return entry_hash(
        sequence=entry.sequence,
        audit_id=entry.audit_id,
        type=entry.type,
        event_id=entry.event_id,
        payload=entry.payload,
        timestamp=entry.timestamp,
        hash_prev=entry.hash_prev,
    )


def verify_chain(entries: Sequence[AuditEntry]) -> bool:
    """True if the entries form an unbroken chain starting at the genesis."""
    return verify_segment(entries, first_sequence=1, hash_prev=GENESIS_HASH)


def verify_segment(entries: Sequence[AuditEntry], *, first_sequence: int, hash_prev: str) -> bool:
    """True if the entries continue the chain right after ``hash_prev``, unbroken."""
    previous = hash_prev
    for expected_sequence, entry in enumerate(entries, start=first_sequence):
        if entry.sequence != expected_sequence or entry.hash_prev != previous:
            return False
        if entry.hash != _expected_hash(entry):
            return False
        previous = entry.hash
    return True
