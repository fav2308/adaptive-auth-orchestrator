"""Postgres review store: queue from the audit trail, verdict + audit in one transaction."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, and_, case, cast, insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from orchestrator.adapters.postgres_store import _append_audit
from orchestrator.adapters.review_store_memory import (
    AUDIT_TYPE,
    DECISION,
    MANUAL_REVIEW,
    verdict_audit_payload,
)
from orchestrator.domain.audit import AuditEntry, DuplicateEntryError
from orchestrator.domain.review import ReviewVerdict
from orchestrator.infra.db import audit_event, review_verdict


class PostgresReviewStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def pending(self, limit: int = 50, now: datetime | None = None) -> tuple[AuditEntry, ...]:
        decided = select(review_verdict.c.decision_audit_id)
        order: list[Any] = [audit_event.c.sequence]
        if now is not None:
            deadline = cast(
                audit_event.c.payload["review_deadline"].astext, DateTime(timezone=True)
            )
            live = and_(deadline.is_not(None), deadline > now)
            # Live deadlines first, earliest first; then the rest, oldest first.
            order = [case((live, 0), else_=1), case((live, deadline)), *order]
        query = (
            select(audit_event)
            .where(
                audit_event.c.type == DECISION,
                audit_event.c.payload["decision"]["outcome"].astext == MANUAL_REVIEW,
                audit_event.c.audit_id.not_in(decided),
            )
            .order_by(*order)
            .limit(limit)
        )
        async with self._engine.connect() as conn:
            return tuple(
                AuditEntry.model_validate(dict(r._mapping)) for r in await conn.execute(query)
            )

    async def verdicts(
        self, since: datetime, until: datetime, limit: int = 5000
    ) -> tuple[ReviewVerdict, ...]:
        query = (
            select(review_verdict)
            .where(review_verdict.c.decided_at >= since, review_verdict.c.decided_at < until)
            .order_by(review_verdict.c.decided_at, review_verdict.c.verdict_id)
            .limit(limit)
        )
        async with self._engine.connect() as conn:
            return tuple(_from_row(r) for r in await conn.execute(query))

    async def verdict_for(self, decision_audit_id: UUID) -> ReviewVerdict | None:
        query = select(review_verdict).where(
            review_verdict.c.decision_audit_id == decision_audit_id
        )
        async with self._engine.connect() as conn:
            row = (await conn.execute(query)).first()
        return _from_row(row) if row else None

    async def record(self, verdict: ReviewVerdict) -> AuditEntry:
        try:
            async with self._engine.begin() as conn:
                await conn.execute(insert(review_verdict).values(**verdict.model_dump()))
                return await _append_audit(
                    conn,
                    audit_id=verdict.verdict_id,
                    audit_type=AUDIT_TYPE,
                    event_id=verdict.event_id,
                    payload=verdict_audit_payload(verdict),
                    timestamp=verdict.decided_at,
                )
        except IntegrityError as exc:
            raise DuplicateEntryError(str(exc.orig)) from exc


def _from_row(row: Any) -> ReviewVerdict:
    return ReviewVerdict.model_validate(dict(row._mapping))
