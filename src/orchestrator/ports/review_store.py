"""Port: manual-review queue and append-only verdicts (ADR-0021)."""

from datetime import datetime
from typing import Protocol
from uuid import UUID

from orchestrator.domain.audit import AuditEntry
from orchestrator.domain.review import ReviewVerdict


class ReviewStore(Protocol):
    async def pending(self, limit: int = 50, now: datetime | None = None) -> tuple[AuditEntry, ...]:
        """``decision`` audit entries with outcome ``manual_review`` and no verdict yet.

        With ``now`` (ADR-0034, decision C): cases whose ``review_deadline`` is still ahead
        come first, earliest deadline first; then the rest (no deadline, or expired), oldest
        first. Without it, oldest first.
        """
        ...

    async def verdict_for(self, decision_audit_id: UUID) -> ReviewVerdict | None: ...

    async def record(self, verdict: ReviewVerdict) -> AuditEntry:
        """Append the verdict and a ``review_verdict`` audit entry atomically.

        Raises ``DuplicateEntryError`` if the decision already has a verdict.
        """
        ...

    async def verdicts(
        self, since: datetime, until: datetime, limit: int = 5000
    ) -> tuple[ReviewVerdict, ...]:
        """Verdicts decided in ``[since, until)``, oldest first, at most ``limit`` (ADR-0046)."""
        ...
