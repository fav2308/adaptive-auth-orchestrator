"""Status of a manual-review case for the consumer that owns it (ADR-0034, decision E).

Derived when read from the case's decision, its verdict and the clock: nothing is stored
for the status itself. The first read past a held Pix's deadline records the expiry as a
``review_expired`` audit entry (append-only), once: its id is derived from the decision's,
so a second reader's write is refused as a duplicate and ignored.
"""

from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid5

from pydantic import JsonValue

from orchestrator.agents.explainer import DecisionNotFoundError
from orchestrator.application.clock import Clock, utc_now
from orchestrator.domain.audit import AuditEntry, DuplicateEntryError
from orchestrator.domain.pix_review import (
    PIX_REVIEW_EXPIRED,
    ReviewStatus,
    recorded_deadline,
    review_status,
)
from orchestrator.domain.review import Verdict
from orchestrator.ports.audit_log import AuditLog
from orchestrator.ports.review_store import ReviewStore

REVIEW_EXPIRED = "review_expired"
#: Namespace of the expiry's audit id: one expiry per decision, whoever reads first.
_EXPIRY_NAMESPACE = UUID("5f1c2a4e-9d1b-4c7e-8a3f-2b6d0e9c4a71")


@dataclass(frozen=True, slots=True)
class ReviewStatusView:
    event_id: UUID
    decision_audit_id: UUID
    status: ReviewStatus
    review_deadline: datetime | None
    #: ``PIX_REVIEW_EXPIRED`` once expired; otherwise ``None``.
    reason_code: str | None
    #: The verdict, if one was recorded (on time or late), and when.
    verdict: Verdict | None
    verdict_at: datetime | None
    late: bool


class ReviewStatusUnavailableError(RuntimeError):
    code = "REVIEW_STATUS_UNAVAILABLE"

    def __init__(self) -> None:
        super().__init__(
            "review status needs the review store: run with the in-memory or postgres audit log"
        )


def expiry_id(decision_audit_id: UUID) -> UUID:
    return uuid5(_EXPIRY_NAMESPACE, str(decision_audit_id))


@dataclass
class ReviewStatusService:
    audit: AuditLog
    reviews: ReviewStore
    clock: Clock = utc_now

    async def status(self, consumer_id: str, event_id: UUID) -> ReviewStatusView:
        """The caller's latest decision for ``event_id``, if it went to manual review.

        Another consumer's event, or a decision not sent to review, answers
        ``DecisionNotFoundError`` (404), as if it did not exist.
        """
        entries = await self.audit.for_event(event_id)
        entry = _latest_review(entries, consumer_id, event_id)
        deadline = recorded_deadline(entry.payload)
        verdict = await self.reviews.verdict_for(entry.audit_id)
        now = self.clock()
        status = review_status(
            deadline,
            verdict.verdict if verdict else None,
            verdict.decided_at if verdict else None,
            now,
        )
        if status is ReviewStatus.EXPIRED and not any(
            e.audit_id == expiry_id(entry.audit_id) for e in entries
        ):
            await self._record_expiry(entry, deadline, now)
        return ReviewStatusView(
            event_id=event_id,
            decision_audit_id=entry.audit_id,
            status=status,
            review_deadline=deadline,
            reason_code=PIX_REVIEW_EXPIRED if status is ReviewStatus.EXPIRED else None,
            verdict=verdict.verdict if verdict else None,
            verdict_at=verdict.decided_at if verdict else None,
            late=verdict.late if verdict else False,
        )

    async def _record_expiry(
        self, entry: AuditEntry, deadline: datetime | None, now: datetime
    ) -> None:
        payload: dict[str, JsonValue] = {
            "decision_audit_id": str(entry.audit_id),
            "review_deadline": deadline.isoformat() if deadline else None,
            "outcome": "deny",
            "reason_code": PIX_REVIEW_EXPIRED,
        }
        # Another reader may have recorded it first: the same fact, so the duplicate is ignored.
        with suppress(DuplicateEntryError):
            await self.audit.append(
                audit_id=expiry_id(entry.audit_id),
                type=REVIEW_EXPIRED,
                event_id=entry.event_id,
                payload=payload,
                timestamp=now,
            )


def _latest_review(entries: tuple[AuditEntry, ...], consumer_id: str, event_id: UUID) -> AuditEntry:
    decisions = [e for e in entries if e.type == "decision" and _consumer(e) == consumer_id]
    if not decisions:
        msg = f"no decision for event {event_id}"
        raise DecisionNotFoundError(msg)
    latest = max(decisions, key=lambda e: e.sequence)
    outcome = latest.payload.get("decision")
    if not isinstance(outcome, dict) or outcome.get("outcome") != "manual_review":
        msg = f"the decision for event {event_id} was not sent to manual review"
        raise DecisionNotFoundError(msg)
    return latest


def _consumer(entry: AuditEntry) -> object:
    event = entry.payload.get("event")
    context = event.get("context") if isinstance(event, dict) else None
    return context.get("consumer_id") if isinstance(context, dict) else None
