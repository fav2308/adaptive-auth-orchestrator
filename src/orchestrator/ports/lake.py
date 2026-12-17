"""Port: the lake as a destination of exported facts (ADR-0014)."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

AUDIT_EVENTS = "audit_events"
DECISIONS = "decisions"
COST_EVENTS = "cost_events"
FACTOR_ATTEMPTS = "factor_attempts"
#: Human verdicts of manual reviews: ground truth, in ``label_verdict`` (ADR-0021).
REVIEW_VERDICTS = "review_verdicts"
#: One row per call to an external provider, for SLA measurement (ADR-0030).
PROVIDER_CALLS = "provider_calls"
#: Tables filled by the export from the orchestrator's own store, in write order.
EXPORT_TABLES: tuple[str, ...] = (
    DECISIONS,
    COST_EVENTS,
    FACTOR_ATTEMPTS,
    REVIEW_VERDICTS,
    PROVIDER_CALLS,
    AUDIT_EVENTS,
)


@dataclass(frozen=True, slots=True)
class ExportCursor:
    """Last audit entry committed to the lake."""

    sequence: int
    hash: str


@dataclass(frozen=True, slots=True)
class ExportChunk:
    """Rows derived from a contiguous run of audit entries, committed all or nothing."""

    first_sequence: int
    last_sequence: int
    last_hash: str
    tables: Mapping[str, Sequence[Mapping[str, Any]]]


class LakeSink(Protocol):
    def cursor(self) -> ExportCursor | None:
        """The committed position, or ``None`` before the first export."""
        ...

    def discard_uncommitted(self) -> int:
        """Remove files of a chunk that was written but never committed; return how many."""
        ...

    def write(self, chunk: ExportChunk) -> None:
        """Write the chunk's files, then commit the new cursor atomically."""
        ...
