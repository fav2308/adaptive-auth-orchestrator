"""Postgres adapters for the append-only facts: audit log, cost ledger, decision journal.

The audit hash chain is extended under a transaction-scoped advisory lock, so concurrent
writers (even across processes) append one at a time and the chain stays valid.
"""

import asyncio
from collections.abc import Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import JsonValue
from sqlalchemy import func, insert, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from orchestrator.adapters.challenge_store_memory import InMemoryChallengeStore
from orchestrator.domain.audit import GENESIS_HASH, AuditEntry, DuplicateEntryError, entry_hash
from orchestrator.domain.challenge import Challenge, FactorAttempt
from orchestrator.domain.context import ConsumptionContext
from orchestrator.domain.cost import CostEvent, CostSummaryRow
from orchestrator.infra.db import audit_event, cost_event

#: Arbitrary constant identifying the audit-chain lock ("AUDI").
AUDIT_CHAIN_LOCK_KEY = 0x41554449


async def _insert_costs(conn: AsyncConnection, events: Sequence[CostEvent]) -> None:
    if not events:
        return
    rows = [
        {
            "cost_event_id": e.cost_event_id,
            "consumer_id": e.context.consumer_id,
            "cost_center": e.context.cost_center,
            "business_unit": e.context.business_unit,
            "use_case": e.context.use_case.value,
            "category": e.category.value,
            "item": e.item,
            "provider": e.provider,
            "quantity": e.quantity,
            "unit_cost_brl": e.unit_cost_brl,
            "cost_brl": e.cost_brl,
            "price_version": e.price_version,
            "triggered_by_event_id": e.triggered_by_event_id,
            "timestamp": e.timestamp,
        }
        for e in events
    ]
    await conn.execute(insert(cost_event), rows)


async def _append_audit(
    conn: AsyncConnection,
    *,
    audit_id: UUID,
    audit_type: str,
    event_id: UUID,
    payload: dict[str, JsonValue],
    timestamp: datetime,
) -> AuditEntry:
    await conn.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": AUDIT_CHAIN_LOCK_KEY})
    last = (
        await conn.execute(
            select(audit_event.c.sequence, audit_event.c.hash)
            .order_by(audit_event.c.sequence.desc())
            .limit(1)
        )
    ).first()
    sequence = (last.sequence if last else 0) + 1
    hash_prev = last.hash if last else GENESIS_HASH
    digest = entry_hash(
        sequence=sequence,
        audit_id=audit_id,
        type=audit_type,
        event_id=event_id,
        payload=payload,
        timestamp=timestamp,
        hash_prev=hash_prev,
    )
    entry = AuditEntry(
        sequence=sequence,
        audit_id=audit_id,
        type=audit_type,
        event_id=event_id,
        payload=payload,
        timestamp=timestamp,
        hash_prev=hash_prev,
        hash=digest,
    )
    await conn.execute(insert(audit_event).values(**entry.model_dump()))
    return entry


def _cost_from_row(row: Any) -> CostEvent:
    return CostEvent(
        cost_event_id=row.cost_event_id,
        context=ConsumptionContext(
            consumer_id=row.consumer_id,
            cost_center=row.cost_center,
            business_unit=row.business_unit,
            use_case=row.use_case,
        ),
        category=row.category,
        item=row.item,
        provider=row.provider,
        quantity=row.quantity,
        unit_cost_brl=row.unit_cost_brl,
        cost_brl=row.cost_brl,
        price_version=row.price_version,
        triggered_by_event_id=row.triggered_by_event_id,
        timestamp=row.timestamp,
    )


def _audit_from_row(row: Any) -> AuditEntry:
    return AuditEntry.model_validate(dict(row._mapping))


class PostgresAuditLog:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def append(
        self,
        *,
        audit_id: UUID,
        type: str,
        event_id: UUID,
        payload: dict[str, JsonValue],
        timestamp: datetime,
        challenge: Challenge | None = None,
        attempts: Sequence[FactorAttempt] = (),
    ) -> AuditEntry:
        try:
            async with self._engine.begin() as conn:
                return await _append_audit(
                    conn,
                    audit_id=audit_id,
                    audit_type=type,
                    event_id=event_id,
                    payload=payload,
                    timestamp=timestamp,
                )
        except IntegrityError as exc:
            raise DuplicateEntryError(str(exc.orig)) from exc

    async def for_event(self, event_id: UUID) -> tuple[AuditEntry, ...]:
        query = (
            select(audit_event)
            .where(audit_event.c.event_id == event_id)
            .order_by(audit_event.c.sequence)
        )
        async with self._engine.connect() as conn:
            return tuple(_audit_from_row(r) for r in await conn.execute(query))

    async def read(self, from_sequence: int = 1, limit: int = 1000) -> tuple[AuditEntry, ...]:
        query = (
            select(audit_event)
            .where(audit_event.c.sequence >= from_sequence)
            .order_by(audit_event.c.sequence)
            .limit(limit)
        )
        async with self._engine.connect() as conn:
            return tuple(_audit_from_row(r) for r in await conn.execute(query))

    async def recent(self, limit: int = 50, type: str | None = None) -> tuple[AuditEntry, ...]:
        query = select(audit_event).order_by(audit_event.c.sequence.desc()).limit(limit)
        if type is not None:
            query = query.where(audit_event.c.type == type)
        async with self._engine.connect() as conn:
            return tuple(_audit_from_row(r) for r in await conn.execute(query))


class PostgresCostLedger:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def append(self, events: Sequence[CostEvent]) -> None:
        try:
            async with self._engine.begin() as conn:
                await _insert_costs(conn, events)
        except IntegrityError as exc:
            raise DuplicateEntryError(str(exc.orig)) from exc

    async def for_event(self, event_id: UUID) -> tuple[CostEvent, ...]:
        query = (
            select(cost_event)
            .where(cost_event.c.triggered_by_event_id == event_id)
            .order_by(cost_event.c.timestamp, cost_event.c.item)
        )
        async with self._engine.connect() as conn:
            return tuple(_cost_from_row(r) for r in await conn.execute(query))

    async def summary(self) -> tuple[CostSummaryRow, ...]:
        return await _cost_summary(self._engine)

    async def count(self) -> int:
        async with self._engine.connect() as conn:
            return int(
                (await conn.execute(select(func.count()).select_from(cost_event))).scalar_one()
            )


class PostgresDecisionJournal:
    """Writes a decision's cost events and audit entry in one database transaction.

    Challenges are not in Postgres yet (Phase 2 step 4): until then they are kept in the
    given in-memory store, written right after the transaction commits.
    """

    def __init__(
        self, engine: AsyncEngine, challenges: InMemoryChallengeStore | None = None
    ) -> None:
        self._engine = engine
        self._challenges = challenges or InMemoryChallengeStore()
        self._lock = asyncio.Lock()

    async def record(
        self,
        *,
        cost_events: Sequence[CostEvent],
        audit_id: UUID,
        audit_type: str,
        event_id: UUID,
        payload: dict[str, JsonValue],
        timestamp: datetime,
        challenge: Challenge | None = None,
        attempts: Sequence[FactorAttempt] = (),
    ) -> AuditEntry:
        async with self._lock:
            self._challenges.check_writable(challenge, attempts)
            try:
                async with self._engine.begin() as conn:
                    await _insert_costs(conn, cost_events)
                    entry = await _append_audit(
                        conn,
                        audit_id=audit_id,
                        audit_type=audit_type,
                        event_id=event_id,
                        payload=payload,
                        timestamp=timestamp,
                    )
            except IntegrityError as exc:
                raise DuplicateEntryError(str(exc.orig)) from exc
            self._challenges.write(challenge, attempts)
            return entry

    @property
    def challenges(self) -> InMemoryChallengeStore:
        return self._challenges


async def _cost_summary(engine: AsyncEngine) -> tuple[CostSummaryRow, ...]:
    query = (
        select(
            cost_event.c.cost_center,
            cost_event.c.business_unit,
            cost_event.c.category,
            cost_event.c.item,
            func.count().label("events"),
            func.sum(cost_event.c.cost_brl).label("total_brl"),
        )
        .group_by(
            cost_event.c.cost_center,
            cost_event.c.business_unit,
            cost_event.c.category,
            cost_event.c.item,
        )
        .order_by(cost_event.c.cost_center, cost_event.c.item)
    )
    async with engine.connect() as conn:
        rows = await conn.execute(query)
        return tuple(CostSummaryRow.model_validate(dict(r._mapping)) for r in rows)
