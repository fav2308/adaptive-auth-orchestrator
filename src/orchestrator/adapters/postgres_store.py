"""Postgres adapters for the append-only facts: audit, costs, challenges, decision journal.

The audit hash chain is extended under a transaction-scoped advisory lock, so concurrent
writers (even across processes) append one at a time and the chain stays valid.
"""

from collections.abc import Mapping, Sequence
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import JsonValue
from sqlalchemy import Integer, case, func, insert, or_, select, text, tuple_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from orchestrator.adapters.budget_log import log_alerts
from orchestrator.application.clock import new_id, utc_now
from orchestrator.domain.audit import GENESIS_HASH, AuditEntry, DuplicateEntryError, entry_hash
from orchestrator.domain.budget import (
    BUDGET_TIMEZONE,
    BudgetAlert,
    SpendKey,
    apply_budgets,
    budget_audit,
    budget_period,
    period_bounds,
)
from orchestrator.domain.challenge import Challenge, FactorAttempt
from orchestrator.domain.context import ConsumptionContext
from orchestrator.domain.cost import CostEvent, CostSummaryRow
from orchestrator.domain.cost_series import DailyCost
from orchestrator.domain.decision_search import ORIGIN_SOURCES, DecisionQuery
from orchestrator.domain.enums import AssuranceLevel, CostCategory
from orchestrator.domain.otp_suspension import OtpSuspensionEvent
from orchestrator.domain.showback import ShowbackLine
from orchestrator.infra.db import (
    audit_event,
    budget_alert,
    budget_spend,
    cost_event,
    factor_attempt,
    otp_suspension_event,
)
from orchestrator.infra.db import challenge as challenge_table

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
            "over_budget": e.over_budget,
        }
        for e in events
    ]
    await conn.execute(insert(cost_event), rows)


async def _spent(conn: AsyncConnection, cost_center: str, period: str) -> Decimal:
    """Month-to-date spend before this write. Runs under the chain lock.

    Reads the latest ``budget_spend`` total through its index. Only when the cost center has
    no total for the month yet (first write of the month, or spend recorded before migration
    0009) does it sum that month's cost events, once.
    """
    latest = await conn.scalar(
        select(budget_spend.c.spent_brl)
        .where(budget_spend.c.cost_center == cost_center, budget_spend.c.period == period)
        .order_by(budget_spend.c.seq.desc())
        .limit(1)
    )
    if latest is not None:
        return Decimal(latest)
    start, end = period_bounds(period)
    total = (
        await conn.execute(
            select(func.coalesce(func.sum(cost_event.c.cost_brl), 0)).where(
                cost_event.c.cost_center == cost_center,
                cost_event.c.timestamp >= start,
                cost_event.c.timestamp < end,
            )
        )
    ).scalar_one()
    return Decimal(total)


async def _raised(conn: AsyncConnection, keys: set[SpendKey]) -> frozenset[tuple[str, str, int]]:
    if not keys:
        return frozenset()
    rows = await conn.execute(
        select(
            budget_alert.c.cost_center, budget_alert.c.period, budget_alert.c.threshold_pct
        ).where(tuple_(budget_alert.c.cost_center, budget_alert.c.period).in_(sorted(keys)))
    )
    return frozenset((r.cost_center, r.period, r.threshold_pct) for r in rows)


async def _write_costs(
    conn: AsyncConnection,
    events: Sequence[CostEvent],
    budgets: Mapping[str, Decimal | None] | None,
    at: datetime,
) -> tuple[tuple[CostEvent, ...], tuple[BudgetAlert, ...]]:
    """Insert cost events, keeping the month-to-date totals and the budget flags/alerts.

    Must run under the chain lock: the totals read here cannot change underneath, and every
    cost event goes through here so the ``budget_spend`` totals never drift.
    """
    if not events:
        return (), ()
    keys = {(e.context.cost_center, budget_period(e.timestamp)) for e in events}
    spent = {key: await _spent(conn, *key) for key in sorted(keys)}
    flagged: tuple[CostEvent, ...] = tuple(events)
    alerts: tuple[BudgetAlert, ...] = ()
    if budgets is not None:
        tracked = {k for k in keys if budgets.get(k[0]) is not None}
        flagged, alerts = apply_budgets(
            events, budgets, spent, await _raised(conn, tracked), new_id, at
        )
    await _insert_costs(conn, flagged)
    totals = dict(spent)
    for e in flagged:
        key = (e.context.cost_center, budget_period(e.timestamp))
        totals[key] += e.cost_brl
    await conn.execute(
        insert(budget_spend),
        [
            {"cost_center": cc, "period": period, "spent_brl": total, "recorded_at": at}
            for (cc, period), total in sorted(totals.items())
        ],
    )
    if alerts:
        await conn.execute(insert(budget_alert), [a.model_dump() for a in alerts])
    return flagged, alerts


def _alert_from_row(row: Any) -> BudgetAlert:
    return BudgetAlert.model_validate(dict(row._mapping))


async def _append_audit(
    conn: AsyncConnection,
    *,
    audit_id: UUID,
    audit_type: str,
    event_id: UUID,
    payload: dict[str, JsonValue],
    timestamp: datetime,
) -> AuditEntry:
    await _lock_chain(conn)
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


_IDS_PER_QUERY = 10_000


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
        over_budget=row.over_budget,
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

    async def for_subject(
        self, subject_id: str, *, type: str = "decision", limit: int = 50
    ) -> tuple[AuditEntry, ...]:
        # Served by the expression index ix_audit_event_subject (migration 0017).
        query = (
            select(audit_event)
            .where(
                audit_event.c.type == type,
                audit_event.c.payload["event"]["subject_id"].astext == subject_id,
            )
            .order_by(audit_event.c.sequence.desc())
            .limit(limit)
        )
        async with self._engine.connect() as conn:
            return tuple(_audit_from_row(r) for r in await conn.execute(query))

    async def decisions(
        self, query: DecisionQuery, *, before: int | None = None, limit: int = 50
    ) -> tuple[AuditEntry, ...]:
        # Mirrors decision_search.matches; walks the primary key backwards from ``before``.
        payload = audit_event.c.payload
        context = payload["event"]["context"]
        decision = payload["decision"]
        score = payload["assessment"]["score"].astext.cast(Integer)
        conditions = [audit_event.c.type == "decision"]
        if before is not None:
            conditions.append(audit_event.c.sequence < before)
        for value, column in (
            (query.use_case, context["use_case"].astext),
            (query.consumer_id, context["consumer_id"].astext),
            (query.cost_center, context["cost_center"].astext),
            (query.outcome, decision["outcome"].astext),
        ):
            if value is not None:
                conditions.append(column == value)
        if query.reason_code is not None:
            conditions.append(decision["reason_codes"].contains([query.reason_code]))
        if query.min_score is not None:
            conditions.append(score >= query.min_score)
        if query.max_score is not None:
            conditions.append(score <= query.max_score)
        if query.since is not None:
            conditions.append(audit_event.c.timestamp >= query.since)
        if query.until is not None:
            conditions.append(audit_event.c.timestamp < query.until)
        if query.origin is not None:
            source = payload["app_signals"]["source"].astext
            if query.origin == "other":
                known = [s.value for s in ORIGIN_SOURCES.values()]
                conditions.append(or_(source.is_(None), source.not_in(known)))
            else:
                conditions.append(source == ORIGIN_SOURCES[query.origin].value)
        statement = (
            select(audit_event)
            .where(*conditions)
            .order_by(audit_event.c.sequence.desc())
            .limit(limit)
        )
        async with self._engine.connect() as conn:
            return tuple(_audit_from_row(r) for r in await conn.execute(statement))

    async def outcome_counts(self, since: datetime, until: datetime) -> dict[str, int]:
        outcome = audit_event.c.payload["decision"]["outcome"].astext
        statement = (
            select(outcome, func.count())
            .where(
                audit_event.c.type == "decision",
                audit_event.c.timestamp >= since,
                audit_event.c.timestamp < until,
            )
            .group_by(outcome)
        )
        async with self._engine.connect() as conn:
            return {str(o): int(n) for o, n in await conn.execute(statement)}

    async def passed_challenges(self, since: datetime, until: datetime) -> int:
        payload = audit_event.c.payload
        statement = select(func.count()).where(
            audit_event.c.type.startswith("challenge_"),
            audit_event.c.timestamp >= since,
            audit_event.c.timestamp < until,
            payload["status_before"].astext == "pending",
            payload["status_after"].astext == "passed",
        )
        async with self._engine.connect() as conn:
            return int((await conn.execute(statement)).scalar_one())


class PostgresCostLedger:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def append(self, events: Sequence[CostEvent]) -> None:
        """Standalone write (no budget flags); still keeps the month-to-date totals."""
        try:
            async with self._engine.begin() as conn:
                await _lock_chain(conn)
                await _write_costs(
                    conn, events, None, max((e.timestamp for e in events), default=utc_now())
                )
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

    async def by_ids(self, ids: Sequence[UUID]) -> tuple[CostEvent, ...]:
        found: list[CostEvent] = []
        wanted = list(dict.fromkeys(ids))
        async with self._engine.connect() as conn:
            # Bounded IN lists: asyncpg accepts at most 32,767 parameters per statement.
            for start in range(0, len(wanted), _IDS_PER_QUERY):
                chunk = wanted[start : start + _IDS_PER_QUERY]
                query = select(cost_event).where(cost_event.c.cost_event_id.in_(chunk))
                found.extend(_cost_from_row(r) for r in await conn.execute(query))
        return tuple(found)

    async def summary(self) -> tuple[CostSummaryRow, ...]:
        return await _cost_summary(self._engine)

    async def spend_by_cost_center(self, period: str) -> dict[str, Decimal]:
        start, end = period_bounds(period)
        query = (
            select(cost_event.c.cost_center, func.sum(cost_event.c.cost_brl).label("total"))
            .where(cost_event.c.timestamp >= start, cost_event.c.timestamp < end)
            .group_by(cost_event.c.cost_center)
            .order_by(cost_event.c.cost_center)
        )
        async with self._engine.connect() as conn:
            return {r.cost_center: Decimal(r.total) for r in await conn.execute(query)}

    async def daily_spend(self, period: str) -> dict[date, Decimal]:
        start, end = period_bounds(period)
        day = func.date(func.timezone(BUDGET_TIMEZONE.key, cost_event.c.timestamp))
        statement = (
            select(day, func.sum(cost_event.c.cost_brl))
            .where(cost_event.c.timestamp >= start, cost_event.c.timestamp < end)
            .group_by(day)
            .order_by(day)
        )
        async with self._engine.connect() as conn:
            return {d: Decimal(total) for d, total in await conn.execute(statement)}

    async def daily_costs(self, period: str) -> tuple[DailyCost, ...]:
        start, end = period_bounds(period)
        day = func.date(func.timezone(BUDGET_TIMEZONE.key, cost_event.c.timestamp))
        keys = (
            day,
            cost_event.c.cost_center,
            cost_event.c.category,
            cost_event.c.item,
            cost_event.c.provider,
        )
        statement = (
            select(*keys, func.count(), func.sum(cost_event.c.cost_brl))
            .where(cost_event.c.timestamp >= start, cost_event.c.timestamp < end)
            .group_by(*keys)
            .order_by(*keys)
        )
        async with self._engine.connect() as conn:
            return tuple(
                DailyCost(
                    day=d,
                    cost_center=cost_center,
                    category=CostCategory(category),
                    item=item,
                    provider=provider,
                    events=int(events),
                    total_brl=Decimal(total),
                )
                for d, cost_center, category, item, provider, events, total in await conn.execute(
                    statement
                )
            )

    async def showback(self, cost_center: str, period: str) -> tuple[ShowbackLine, ...]:
        start, end = period_bounds(period)
        keys = (
            cost_event.c.consumer_id,
            cost_event.c.use_case,
            cost_event.c.category,
            cost_event.c.item,
            cost_event.c.provider,
            cost_event.c.price_version,
        )
        over = case((cost_event.c.over_budget, cost_event.c.cost_brl), else_=0)
        query = (
            select(
                *keys,
                func.count().label("events"),
                func.sum(cost_event.c.cost_brl).label("total_brl"),
                func.sum(over).label("over_budget_brl"),
            )
            .where(
                cost_event.c.cost_center == cost_center,
                cost_event.c.timestamp >= start,
                cost_event.c.timestamp < end,
            )
            .group_by(*keys)
            .order_by(*keys)
        )
        async with self._engine.connect() as conn:
            return tuple(
                ShowbackLine.model_validate(dict(r._mapping)) for r in await conn.execute(query)
            )

    async def budget_alerts(self, period: str | None = None) -> tuple[BudgetAlert, ...]:
        query = select(budget_alert).order_by(budget_alert.c.raised_at, budget_alert.c.period)
        if period is not None:
            query = query.where(budget_alert.c.period == period)
        async with self._engine.connect() as conn:
            return tuple(_alert_from_row(r) for r in await conn.execute(query))

    async def count(self) -> int:
        async with self._engine.connect() as conn:
            return int(
                (await conn.execute(select(func.count()).select_from(cost_event))).scalar_one()
            )


class PostgresDecisionJournal:
    """Writes every fact of a decision or challenge step in one database transaction."""

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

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
        budgets: Mapping[str, Decimal | None] | None = None,
        suspension: OtpSuspensionEvent | None = None,
    ) -> AuditEntry:
        alerts: tuple[BudgetAlert, ...] = ()
        try:
            async with self._engine.begin() as conn:
                # One lock for the whole unit: the audit chain, the attempt seq checks and the
                # month-to-date budget spend below see a stable view (one writer at a time).
                await _lock_chain(conn)
                if challenge is not None:
                    await _insert_challenge(conn, challenge)
                await _insert_attempts(conn, attempts)
                if suspension is not None:
                    await conn.execute(
                        insert(otp_suspension_event).values(**suspension.model_dump(mode="python"))
                    )
                cost_events, alerts = await _write_costs(conn, cost_events, budgets, timestamp)
                if budgets is not None:
                    payload = {**payload, "budget": budget_audit(cost_events, alerts)}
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
        log_alerts(alerts)
        return entry


class PostgresChallengeStore:
    """Read side of challenges and attempts (writes go through the journal)."""

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def get(self, challenge_id: UUID) -> Challenge | None:
        query = select(challenge_table).where(challenge_table.c.challenge_id == challenge_id)
        async with self._engine.connect() as conn:
            row = (await conn.execute(query)).first()
        return _challenge_from_row(row) if row else None

    async def otp_suspensions(self, subject_id: str) -> tuple[OtpSuspensionEvent, ...]:
        query = (
            select(otp_suspension_event)
            .where(otp_suspension_event.c.subject_id == subject_id)
            .order_by(
                otp_suspension_event.c.occurred_at, otp_suspension_event.c.suspension_event_id
            )
        )
        async with self._engine.connect() as conn:
            return tuple(
                OtpSuspensionEvent.model_validate(dict(r._mapping))
                for r in await conn.execute(query)
            )

    async def attempts(self, challenge_id: UUID) -> tuple[FactorAttempt, ...]:
        query = (
            select(factor_attempt)
            .where(factor_attempt.c.challenge_id == challenge_id)
            .order_by(factor_attempt.c.seq)
        )
        async with self._engine.connect() as conn:
            return tuple(
                FactorAttempt.model_validate(dict(r._mapping)) for r in await conn.execute(query)
            )


async def _lock_chain(conn: AsyncConnection) -> None:
    await conn.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": AUDIT_CHAIN_LOCK_KEY})


async def _insert_challenge(conn: AsyncConnection, challenge: Challenge) -> None:
    ctx = challenge.context
    await conn.execute(
        insert(challenge_table).values(
            challenge_id=challenge.challenge_id,
            event_id=challenge.event_id,
            consumer_id=ctx.consumer_id,
            cost_center=ctx.cost_center,
            business_unit=ctx.business_unit,
            use_case=ctx.use_case.value,
            subject_id=challenge.subject_id,
            required_assurance=int(challenge.required_assurance),
            initial_factor=challenge.initial_factor.value,
            created_at=challenge.created_at,
            expires_at=challenge.expires_at,
            max_attempts=challenge.max_attempts,
            max_dispatches=challenge.max_dispatches,
        )
    )


async def _insert_attempts(conn: AsyncConnection, attempts: Sequence[FactorAttempt]) -> None:
    """Insert attempts whose ``seq`` continues each challenge's log without gaps.

    The primary key rejects a taken ``seq``; the gap check below rejects the rest.
    """
    if not attempts:
        return
    next_seq: dict[UUID, int] = {}
    for attempt in attempts:
        cid = attempt.challenge_id
        if cid not in next_seq:
            last = await conn.scalar(
                select(func.coalesce(func.max(factor_attempt.c.seq), 0)).where(
                    factor_attempt.c.challenge_id == cid
                )
            )
            next_seq[cid] = int(last or 0) + 1
        if attempt.seq != next_seq[cid]:
            msg = f"attempt seq {attempt.seq} of challenge {cid} is taken or out of order"
            raise DuplicateEntryError(msg)
        next_seq[cid] += 1
    await conn.execute(
        insert(factor_attempt),
        [
            {
                "challenge_id": a.challenge_id,
                "seq": a.seq,
                "kind": a.kind.value,
                "factor": a.factor.value,
                "result": a.result.value,
                "occurred_at": a.occurred_at,
                "provider_reference": a.provider_reference,
                "provider": a.provider,
                "provider_status": a.provider_status.value if a.provider_status else None,
                "latency_ms": a.latency_ms,
            }
            for a in attempts
        ],
    )


def _challenge_from_row(row: Any) -> Challenge:
    return Challenge(
        challenge_id=row.challenge_id,
        event_id=row.event_id,
        context=ConsumptionContext(
            consumer_id=row.consumer_id,
            cost_center=row.cost_center,
            business_unit=row.business_unit,
            use_case=row.use_case,
        ),
        subject_id=row.subject_id,
        required_assurance=AssuranceLevel(row.required_assurance),
        initial_factor=row.initial_factor,
        created_at=row.created_at,
        expires_at=row.expires_at,
        max_attempts=row.max_attempts,
        max_dispatches=row.max_dispatches,
    )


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
