"""Overview metrics of the operator dashboard, per role (ADR-0046).

Pure functions over what the stores already recorded; nothing here is estimated except the
month-end projection, which says so.

* **Analyst**: health of the manual-review queue (how many cases, how many with a live
  deadline, how many urgent, how many past it), the verdicts of a window and how often the
  analyst agreed with the case-review agent, and the mix of decision outcomes in the window.
* **FinOps**: the budget month's spend against the budget, its daily series, the burn rate
  and a linear month-end projection, and the North Star (docs/product/metrics.md):
  **secured authentications per BRL spent**. A secured authentication is a decision allowed
  without friction or a challenge that passed (ADR-0046). The "at constant fraud loss" part
  of the North Star needs fraud labels and is not measured here.

Days are calendar days in ``BUDGET_TIMEZONE`` (Brasília), like the budget month.
"""

from collections.abc import Iterable, Mapping
from datetime import date, datetime, timedelta
from decimal import Decimal

from pydantic import AwareDatetime, BaseModel, Field

from orchestrator.domain.audit import AuditEntry
from orchestrator.domain.budget import BUDGET_TIMEZONE, Period, period_bounds
from orchestrator.domain.enums import Outcome
from orchestrator.domain.pix_review import recorded_deadline
from orchestrator.domain.primitives import BRL, FROZEN
from orchestrator.domain.review import ReviewVerdict, Verdict

#: A live deadline closer than this is urgent; the case desk's clock uses the same value.
URGENT = timedelta(minutes=5)
#: The queue is read up to this many cases; beyond it the overview says ``truncated``.
QUEUE_SCAN_LIMIT = 1000
#: Verdicts read for one window; beyond it the overview says ``truncated``.
VERDICT_SCAN_LIMIT = 5000
DEFAULT_WINDOW_DAYS = 7
MAX_WINDOW_DAYS = 31

_MONEY = Decimal("0.0001")
_RATE = Decimal("0.0001")
_PCT = Decimal("0.01")


def local_day(at: datetime) -> date:
    return at.astimezone(BUDGET_TIMEZONE).date()


def day_start(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, tzinfo=BUDGET_TIMEZONE)


def window(now: datetime, days: int) -> tuple[datetime, datetime]:
    """The last ``days`` calendar days, today included: start of the first one until ``now``."""
    first = local_day(now) - timedelta(days=days - 1)
    return day_start(first), now


def _ratio(part: int | Decimal, whole: int | Decimal) -> Decimal | None:
    return (Decimal(part) / Decimal(whole)).quantize(_RATE) if whole else None


class QueueHealth(BaseModel):
    model_config = FROZEN

    pending: int = Field(ge=0)
    #: More cases wait than were read (``QUEUE_SCAN_LIMIT``): the counts are a floor.
    truncated: bool
    live_deadline: int = Field(ge=0)
    urgent: int = Field(ge=0)
    passed_deadline: int = Field(ge=0)
    no_deadline: int = Field(ge=0)
    oldest_decided_at: AwareDatetime | None


def queue_health(
    entries: Iterable[AuditEntry], now: datetime, *, limit: int = QUEUE_SCAN_LIMIT
) -> QueueHealth:
    """Counts of the pending manual-review cases (their ``decision`` audit entries)."""
    cases = list(entries)
    deadlines = [recorded_deadline(e.payload) for e in cases]
    live = [d for d in deadlines if d is not None and d > now]
    return QueueHealth(
        pending=len(cases),
        truncated=len(cases) >= limit,
        live_deadline=len(live),
        urgent=sum(1 for d in live if d - now <= URGENT),
        passed_deadline=sum(1 for d in deadlines if d is not None and d <= now),
        no_deadline=sum(1 for d in deadlines if d is None),
        oldest_decided_at=min((e.timestamp for e in cases), default=None),
    )


class VerdictDay(BaseModel):
    model_config = FROZEN

    day: date
    verdicts: int = Field(ge=0)
    with_opinion: int = Field(ge=0)
    agreed: int = Field(ge=0)


class VerdictStats(BaseModel):
    model_config = FROZEN

    verdicts: int = Field(ge=0)
    truncated: bool
    by_verdict: dict[Verdict, int]
    late: int = Field(ge=0)
    #: Verdicts recorded after the analyst saw an agent opinion.
    with_opinion: int = Field(ge=0)
    agreed: int = Field(ge=0)
    #: ``agreed / with_opinion``; ``None`` when no verdict had an opinion.
    agreement_rate: Decimal | None
    days: list[VerdictDay]


def _days(first: date, last: date) -> list[date]:
    return [first + timedelta(days=i) for i in range((last - first).days + 1)]


def verdict_stats(
    verdicts: Iterable[ReviewVerdict],
    since: datetime,
    until: datetime,
    *,
    limit: int = VERDICT_SCAN_LIMIT,
) -> VerdictStats:
    items = list(verdicts)
    per_day = {d: [0, 0, 0] for d in _days(local_day(since), local_day(until))}
    by_verdict = dict.fromkeys(Verdict, 0)
    with_opinion = agreed = late = 0
    for v in items:
        by_verdict[v.verdict] += 1
        late += v.late
        counts = per_day.setdefault(local_day(v.decided_at), [0, 0, 0])
        counts[0] += 1
        if v.agreed_with_agent is not None:
            with_opinion += 1
            counts[1] += 1
        if v.agreed_with_agent:
            agreed += 1
            counts[2] += 1
    return VerdictStats(
        verdicts=len(items),
        truncated=len(items) >= limit,
        by_verdict=by_verdict,
        late=late,
        with_opinion=with_opinion,
        agreed=agreed,
        agreement_rate=_ratio(agreed, with_opinion),
        days=[
            VerdictDay(day=d, verdicts=c[0], with_opinion=c[1], agreed=c[2])
            for d, c in sorted(per_day.items())
        ],
    )


class OutcomeMix(BaseModel):
    model_config = FROZEN

    total: int = Field(ge=0)
    by_outcome: dict[Outcome, int]


def outcome_mix(counts: Mapping[str, int]) -> OutcomeMix:
    """Decision counts per outcome; every outcome is present, unknown values are ignored."""
    by_outcome = {o: counts.get(o.value, 0) for o in Outcome}
    return OutcomeMix(total=sum(by_outcome.values()), by_outcome=by_outcome)


class AnalystOverview(BaseModel):
    model_config = FROZEN

    generated_at: AwareDatetime
    window_days: int = Field(ge=1)
    since: AwareDatetime
    until: AwareDatetime
    queue: QueueHealth
    verdicts: VerdictStats
    decisions: OutcomeMix


class SpendDay(BaseModel):
    model_config = FROZEN

    day: date
    spent_brl: BRL


class Burn(BaseModel):
    """Spend per elapsed day and a straight-line month-end projection (an estimate)."""

    model_config = FROZEN

    days_elapsed: int = Field(ge=0)
    days_in_month: int = Field(ge=28)
    per_day_brl: BRL
    projected_brl: BRL
    #: Projection over budget, in percent; ``None`` without a budget.
    projected_pct: Decimal | None
    projected_over_budget: bool


def days_elapsed(period: str, now: datetime) -> tuple[int, int]:
    """Days of the budget month already begun at ``now`` (today counts), and its length."""
    start, end = period_bounds(period)
    length = (end.date() - start.date()).days
    if now < start:
        return 0, length
    if now >= end:
        return length, length
    return (local_day(now) - start.date()).days + 1, length


def burn(spent: Decimal, budget: Decimal | None, period: str, now: datetime) -> Burn:
    elapsed, length = days_elapsed(period, now)
    per_day = (spent / elapsed).quantize(_MONEY) if elapsed else Decimal(0).quantize(_MONEY)
    projected = (spent if elapsed >= length else per_day * length).quantize(_MONEY)
    pct = (projected * 100 / budget).quantize(_PCT) if budget else None
    return Burn(
        days_elapsed=elapsed,
        days_in_month=length,
        per_day_brl=per_day,
        projected_brl=projected,
        projected_pct=pct,
        projected_over_budget=bool(budget) and projected > (budget or 0),
    )


def spend_days(period: str, now: datetime, by_day: Mapping[date, Decimal]) -> list[SpendDay]:
    """One entry per elapsed day of the month, zero where nothing was spent."""
    start, _ = period_bounds(period)
    elapsed, _ = days_elapsed(period, now)
    first = start.date()
    return [
        SpendDay(day=d, spent_brl=by_day.get(d, Decimal(0)).quantize(_MONEY))
        for d in (first + timedelta(days=i) for i in range(elapsed))
    ]


class NorthStar(BaseModel):
    """Secured authentications per BRL spent (docs/product/metrics.md, ADR-0046)."""

    model_config = FROZEN

    secured: int = Field(ge=0)
    frictionless: int = Field(ge=0)
    challenges_passed: int = Field(ge=0)
    spent_brl: BRL
    #: ``secured / spent``; ``None`` when nothing was spent.
    secured_per_brl: Decimal | None
    #: ``spent / secured``; ``None`` when nothing was secured.
    cost_per_secured_brl: Decimal | None


def north_star(decisions: OutcomeMix, challenges_passed: int, spent: Decimal) -> NorthStar:
    frictionless = decisions.by_outcome[Outcome.ALLOW]
    secured = frictionless + challenges_passed
    return NorthStar(
        secured=secured,
        frictionless=frictionless,
        challenges_passed=challenges_passed,
        spent_brl=spent.quantize(_MONEY),
        secured_per_brl=_ratio(secured, spent),
        cost_per_secured_brl=(spent / secured).quantize(_MONEY) if secured else None,
    )


class FinopsOverview(BaseModel):
    model_config = FROZEN

    period: Period
    generated_at: AwareDatetime
    spent_brl: BRL
    budget_brl: BRL
    consumed_pct: Decimal | None
    burn: Burn
    days: list[SpendDay]
    decisions: OutcomeMix
    #: Decisions allowed without a challenge over all decisions of the month.
    frictionless_rate: Decimal | None
    north_star: NorthStar


def finops_overview(
    *,
    period: str,
    now: datetime,
    spent: Decimal,
    budget: Decimal,
    by_day: Mapping[date, Decimal],
    outcomes: Mapping[str, int],
    challenges_passed: int,
) -> FinopsOverview:
    decisions = outcome_mix(outcomes)
    return FinopsOverview(
        period=period,
        generated_at=now,
        spent_brl=spent.quantize(_MONEY),
        budget_brl=budget.quantize(_MONEY),
        consumed_pct=(spent * 100 / budget).quantize(_PCT) if budget else None,
        burn=burn(spent, budget or None, period, now),
        days=spend_days(period, now, by_day),
        decisions=decisions,
        frictionless_rate=_ratio(decisions.by_outcome[Outcome.ALLOW], decisions.total),
        north_star=north_star(decisions, challenges_passed, spent),
    )
