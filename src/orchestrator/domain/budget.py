"""Monthly budgets per cost center (FR-10, product decision C).

* The budget of a cost center is the sum of ``monthly_budget_brl`` of its active consumers.
* The month is the calendar month in ``BUDGET_TIMEZONE`` (Brasília time), e.g. ``2026-12``.
* When month-to-date spend reaches 80% and then 100% of the budget, an alert is raised once
  per cost center, month and threshold.
* A cost event that takes the spend above the budget is flagged ``over_budget``.
* Reaching the budget **changes nothing in security or in the decision**: no factor is
  downgraded and no request is refused. It is recorded, alerted and flagged only.

Pure functions: the journal adapters read the month-to-date spend and the alerts already
raised inside their write transaction and call ``apply_budgets``.
"""

from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, BaseModel, Field, JsonValue, StringConstraints

from orchestrator.domain.cost import CostEvent
from orchestrator.domain.primitives import BRL, FROZEN, Identifier

BUDGET_TIMEZONE = ZoneInfo("America/Sao_Paulo")
#: Alert thresholds, in percent of the monthly budget.
ALERT_THRESHOLDS_PCT: tuple[int, ...] = (80, 100)

#: Budget month, ``YYYY-MM`` in ``BUDGET_TIMEZONE``.
Period = Annotated[str, StringConstraints(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]


def budget_period(at: datetime) -> str:
    return at.astimezone(BUDGET_TIMEZONE).strftime("%Y-%m")


def period_bounds(period: str) -> tuple[datetime, datetime]:
    """Start (inclusive) and end (exclusive) of a budget month, as aware datetimes."""
    year, month = (int(p) for p in period.split("-"))
    start = datetime(year, month, 1, tzinfo=BUDGET_TIMEZONE)
    end = datetime(year + month // 12, month % 12 + 1, 1, tzinfo=BUDGET_TIMEZONE)
    return start, end


class BudgetAlert(BaseModel):
    """Month-to-date spend of a cost center reached a threshold of its budget."""

    model_config = FROZEN

    alert_id: UUID
    cost_center: Identifier
    period: Period
    threshold_pct: int = Field(gt=0)
    budget_brl: BRL
    spent_brl: BRL
    triggered_by_event_id: UUID
    raised_at: AwareDatetime


#: (cost_center, period)
SpendKey = tuple[str, str]


def apply_budgets(
    events: Sequence[CostEvent],
    budgets: Mapping[str, Decimal | None],
    spent_before: Mapping[SpendKey, Decimal],
    raised: frozenset[tuple[str, str, int]],
    new_id: Callable[[], UUID],
    raised_at: datetime,
) -> tuple[tuple[CostEvent, ...], tuple[BudgetAlert, ...]]:
    """Flag events over budget and raise the alerts crossed, in event order.

    ``spent_before`` is the month-to-date spend before these events; ``raised`` holds the
    ``(cost_center, period, threshold_pct)`` alerts already raised. Cost centers without a
    budget (``None``) are not tracked.
    """
    running = dict(spent_before)
    seen = set(raised)
    flagged: list[CostEvent] = []
    alerts: list[BudgetAlert] = []
    for event in events:
        cost_center = event.context.cost_center
        budget = budgets.get(cost_center)
        if budget is None:
            flagged.append(event)
            continue
        key = (cost_center, budget_period(event.timestamp))
        spent = running.get(key, Decimal(0)) + event.cost_brl
        running[key] = spent
        flagged.append(event.model_copy(update={"over_budget": spent > budget}))
        for pct in ALERT_THRESHOLDS_PCT:
            alert_key = (*key, pct)
            if alert_key in seen or spent < budget * pct / 100:
                continue
            seen.add(alert_key)
            alerts.append(
                BudgetAlert(
                    alert_id=new_id(),
                    cost_center=cost_center,
                    period=key[1],
                    threshold_pct=pct,
                    budget_brl=budget,
                    spent_brl=spent,
                    triggered_by_event_id=event.triggered_by_event_id,
                    raised_at=raised_at,
                )
            )
    return tuple(flagged), tuple(alerts)


def budget_audit(events: Sequence[CostEvent], alerts: Sequence[BudgetAlert]) -> JsonValue:
    """What the audit entry records about budgets for one journal write."""
    return {
        "over_budget_cost_event_ids": [str(e.cost_event_id) for e in events if e.over_budget],
        "alerts": [
            {
                "cost_center": a.cost_center,
                "period": a.period,
                "threshold_pct": a.threshold_pct,
                "budget_brl": str(a.budget_brl),
                "spent_brl": str(a.spent_brl),
            }
            for a in alerts
        ],
    }
