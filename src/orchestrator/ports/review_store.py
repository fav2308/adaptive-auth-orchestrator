"""Port: manual-review queue and append-only verdicts (ADR-0021)."""

from typing import Protocol
from uuid import UUID

from orchestrator.domain.audit import AuditEntry
from orchestrator.domain.review import ReviewVerdict


class ReviewStore(Protocol):
    async def pending(self, limit: int = 50) -> tuple[AuditEntry, ...]:
        """``decision`` audit entries with outcome ``manual_review`` and no verdict yet,
        oldest first."""
        ...

    async def verdict_for(self, decision_audit_id: UUID) -> ReviewVerdict | None: ...

    async def record(self, verdict: ReviewVerdict) -> AuditEntry:
        """Append the verdict and a ``review_verdict`` audit entry atomically.

        Raises ``DuplicateEntryError`` if the decision already has a verdict.
        """
        ...
