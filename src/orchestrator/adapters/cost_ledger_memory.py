"""In-memory append-only cost ledger."""

import asyncio
from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from uuid import UUID

from orchestrator.domain.audit import DuplicateEntryError
from orchestrator.domain.budget import BUDGET_TIMEZONE, BudgetAlert, budget_period
from orchestrator.domain.cost import CostEvent, CostSummaryRow
from orchestrator.domain.cost_series import DailyCost
from orchestrator.domain.enums import CostCategory
from orchestrator.domain.showback import ShowbackLine


class InMemoryCostLedger:
    def __init__(self) -> None:
        self._events: list[CostEvent] = []
        self._ids: set[UUID] = set()
        self._alerts: list[BudgetAlert] = []
        self._lock = asyncio.Lock()

    async def append(self, events: Sequence[CostEvent]) -> None:
        async with self._lock:
            new_ids = [e.cost_event_id for e in events]
            if len(new_ids) != len(set(new_ids)) or self._ids.intersection(new_ids):
                msg = "cost_event_id already recorded; cost events are append-only"
                raise DuplicateEntryError(msg)
            self._events.extend(events)
            self._ids.update(new_ids)

    def append_alerts(self, alerts: Sequence[BudgetAlert]) -> None:
        """Called by the journal under its lock; one alert per cost center/month/threshold."""
        taken = {(a.cost_center, a.period, a.threshold_pct) for a in self._alerts}
        for alert in alerts:
            key = (alert.cost_center, alert.period, alert.threshold_pct)
            if key in taken:
                msg = f"budget alert {key} already raised"
                raise DuplicateEntryError(msg)
            taken.add(key)
        self._alerts.extend(alerts)

    def spent(self, cost_center: str, period: str) -> Decimal:
        return sum(
            (
                e.cost_brl
                for e in self._events
                if e.context.cost_center == cost_center and budget_period(e.timestamp) == period
            ),
            Decimal(0),
        )

    def raised(self) -> frozenset[tuple[str, str, int]]:
        return frozenset((a.cost_center, a.period, a.threshold_pct) for a in self._alerts)

    async def spend_by_cost_center(self, period: str) -> dict[str, Decimal]:
        totals: dict[str, Decimal] = {}
        for e in self._events:
            if budget_period(e.timestamp) == period:
                cc = e.context.cost_center
                totals[cc] = totals.get(cc, Decimal(0)) + e.cost_brl
        return dict(sorted(totals.items()))

    async def daily_spend(self, period: str) -> dict[date, Decimal]:
        totals: dict[date, Decimal] = {}
        for e in self._events:
            if budget_period(e.timestamp) == period:
                day = e.timestamp.astimezone(BUDGET_TIMEZONE).date()
                totals[day] = totals.get(day, Decimal(0)) + e.cost_brl
        return dict(sorted(totals.items()))

    async def daily_costs(self, period: str) -> tuple[DailyCost, ...]:
        groups: dict[tuple[date, str, str, str, str], list[Decimal]] = {}
        for e in self._events:
            if budget_period(e.timestamp) != period:
                continue
            day = e.timestamp.astimezone(BUDGET_TIMEZONE).date()
            key = (day, e.context.cost_center, e.category.value, e.item, e.provider)
            group = groups.setdefault(key, [Decimal(0), Decimal(0)])
            group[0] += 1
            group[1] += e.cost_brl
        return tuple(
            DailyCost(
                day=day,
                cost_center=cost_center,
                category=CostCategory(category),
                item=item,
                provider=provider,
                events=int(events),
                total_brl=total,
            )
            for (day, cost_center, category, item, provider), (events, total) in sorted(
                groups.items()
            )
        )

    async def showback(self, cost_center: str, period: str) -> tuple[ShowbackLine, ...]:
        groups: dict[tuple[str, ...], list[CostEvent]] = {}
        for e in self._events:
            if e.context.cost_center != cost_center or budget_period(e.timestamp) != period:
                continue
            key = (
                e.context.consumer_id,
                e.context.use_case.value,
                e.category.value,
                e.item,
                e.provider,
                e.price_version,
            )
            groups.setdefault(key, []).append(e)
        return tuple(
            ShowbackLine(
                consumer_id=consumer,
                use_case=use_case,
                category=category,
                item=item,
                provider=provider,
                price_version=version,
                events=len(events),
                total_brl=sum((e.cost_brl for e in events), Decimal(0)),
                over_budget_brl=sum((e.cost_brl for e in events if e.over_budget), Decimal(0)),
            )
            for (consumer, use_case, category, item, provider, version), events in sorted(
                groups.items()
            )
        )

    async def budget_alerts(self, period: str | None = None) -> tuple[BudgetAlert, ...]:
        return tuple(a for a in self._alerts if period is None or a.period == period)

    async def for_event(self, event_id: UUID) -> tuple[CostEvent, ...]:
        return tuple(e for e in self._events if e.triggered_by_event_id == event_id)

    async def by_ids(self, ids: Sequence[UUID]) -> tuple[CostEvent, ...]:
        wanted = set(ids)
        return tuple(e for e in self._events if e.cost_event_id in wanted)

    async def summary(self) -> tuple[CostSummaryRow, ...]:
        totals: dict[tuple[str, str, str, str], tuple[int, Decimal]] = {}
        for e in self._events:
            key = (e.context.cost_center, e.context.business_unit, e.category.value, e.item)
            count, total = totals.get(key, (0, Decimal(0)))
            totals[key] = (count + 1, total + e.cost_brl)
        return tuple(
            CostSummaryRow(
                cost_center=cc,
                business_unit=bu,
                category=category,
                item=item,
                events=count,
                total_brl=total,
            )
            for (cc, bu, category, item), (count, total) in sorted(totals.items())
        )
