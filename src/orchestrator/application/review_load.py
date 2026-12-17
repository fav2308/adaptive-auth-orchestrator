"""Review queue load by hour of the day, from a lake replay (ADR-0034, step 3).

The backtest replays the lake; this collects, for one candidate, the cases that end with a
person, by Brasília day and hour. Held Pix have a deadline (30 or 60 minutes); the other
cases (credit, profile change, failed bureau selfies) have none and wait for the same
analysts. For each hour, Erlang C gives the analysts needed to meet the deadline for the
target share of held Pix, at that hour's mean and at its busiest day. Then the real arrivals
are replayed through 1, 2, ... analysts on duty around the clock, to see how many held Pix
would expire (bursts from one account are where a steady-state formula is wrong).

A planning estimate for the product owner: it reads synthetic arrivals and decides nothing.
"""

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime

from pydantic import AwareDatetime, BaseModel

from orchestrator.application.backtest import Replayed
from orchestrator.domain.enums import Outcome, UseCase
from orchestrator.domain.pix_review import (
    BRASILIA,
    PixReviewDeadline,
    deadline_minutes,
    review_deadline,
)
from orchestrator.domain.primitives import FROZEN
from orchestrator.domain.queue_sizing import Arrival, analysts_needed, replay_queue

HOURS = range(24)
#: The replay stops at the first staffing that meets every deadline, or at this many analysts.
MAX_REPLAYED_ANALYSTS = 10


class HourLoad(BaseModel):
    model_config = FROZEN

    hour: int
    deadline_minutes: int
    held_pix: int
    legit_held_pix: int
    held_pix_per_day: float
    #: Held Pix in this hour on its busiest day.
    held_pix_peak: int
    other_reviews: int
    other_reviews_per_day: float
    analysts_at_mean: int
    analysts_at_peak: int
    #: Held Pix of this hour that expire in the replay, with 1, 2, ... analysts on duty.
    expired_by_staff: list[int]


class StaffLevel(BaseModel):
    """The real arrivals replayed with ``analysts`` on duty around the clock."""

    model_config = FROZEN

    analysts: int
    on_time_rate: float
    expired: int
    legit_expired: int


class ReviewLoadReport(BaseModel):
    model_config = FROZEN

    candidate: str
    start: AwareDatetime
    end: AwareDatetime
    days: int
    handle_minutes: float
    service_level: float
    deadline: PixReviewDeadline
    held_pix: int
    legit_held_pix: int
    other_reviews: int
    hours: list[HourLoad]
    staff_levels: list[StaffLevel]

    @property
    def recommended_staff(self) -> StaffLevel | None:
        """Fewest analysts on duty that meet the service level in the replay."""
        met = [s for s in self.staff_levels if s.on_time_rate >= self.service_level]
        return met[0] if met else None

    @property
    def analyst_hours_at_peak(self) -> int:
        return sum(h.analysts_at_peak for h in self.hours)

    @property
    def analyst_hours_at_mean(self) -> int:
        return sum(h.analysts_at_mean for h in self.hours)


@dataclass
class ReviewLoadCollector:
    """Observer for ``Backtester``: keeps the cases of ``candidate`` that end with a person."""

    candidate: str
    #: Held Pix: when, and whether it was legitimate.
    held: list[tuple[datetime, bool]] = field(default_factory=list)
    others: Counter[int] = field(default_factory=Counter)

    def __call__(self, replayed: Replayed) -> None:
        if replayed.candidate != self.candidate or not replayed.to_review:
            return
        event = replayed.item.event
        if (
            event.context.use_case is UseCase.PIX
            and replayed.decision.outcome is Outcome.MANUAL_REVIEW
        ):
            self.held.append((event.timestamp, not replayed.item.is_fraud))
        else:
            self.others[event.timestamp.astimezone(BRASILIA).hour] += 1


def build_review_load(
    collector: ReviewLoadCollector,
    rule: PixReviewDeadline,
    *,
    start: datetime,
    end: datetime,
    handle_minutes: float,
    service_level: float,
) -> ReviewLoadReport:
    days = max(1, round((end - start).total_seconds() / 86_400))
    local_hours = [at.astimezone(BRASILIA) for at, _ in collector.held]
    by_hour = Counter(t.hour for t in local_hours)
    by_day_hour = Counter((t.date(), t.hour) for t in local_hours)
    legit_by_hour = Counter(
        t.hour for t, (_, legit) in zip(local_hours, collector.held, strict=True) if legit
    )
    peak: Counter[int] = Counter()
    for (_, hour), count in by_day_hour.items():
        peak[hour] = max(peak[hour], count)
    arrivals = [Arrival(at, review_deadline(rule, at)) for at, _ in collector.held]
    levels: list[StaffLevel] = []
    expired_by_hour: dict[int, list[int]] = {h: [] for h in HOURS}
    for analysts in range(1, MAX_REPLAYED_ANALYSTS + 1):
        if not arrivals:
            break
        flags = replay_queue(arrivals, analysts, handle_minutes)
        missed = [i for i, ok in enumerate(flags) if not ok]
        levels.append(
            StaffLevel(
                analysts=analysts,
                on_time_rate=sum(flags) / len(flags),
                expired=len(missed),
                legit_expired=sum(collector.held[i][1] for i in missed),
            )
        )
        missed_hours = Counter(local_hours[i].hour for i in missed)
        for hour in HOURS:
            expired_by_hour[hour].append(missed_hours[hour])
        if not missed:
            break
    hours = []
    for hour in HOURS:
        minutes = deadline_minutes(rule, hour)
        mean = by_hour[hour] / days
        at_mean = analysts_needed(mean, handle_minutes, minutes, service_level)
        hours.append(
            HourLoad(
                hour=hour,
                deadline_minutes=minutes,
                held_pix=by_hour[hour],
                legit_held_pix=legit_by_hour[hour],
                held_pix_per_day=mean,
                held_pix_peak=peak[hour],
                other_reviews=collector.others[hour],
                other_reviews_per_day=collector.others[hour] / days,
                analysts_at_mean=at_mean,
                analysts_at_peak=analysts_needed(
                    peak[hour], handle_minutes, minutes, service_level
                ),
                expired_by_staff=expired_by_hour[hour],
            )
        )
    return ReviewLoadReport(
        candidate=collector.candidate,
        start=start,
        end=end,
        days=days,
        handle_minutes=handle_minutes,
        service_level=service_level,
        deadline=rule,
        held_pix=len(collector.held),
        legit_held_pix=sum(legit for _, legit in collector.held),
        other_reviews=sum(collector.others.values()),
        hours=hours,
        staff_levels=levels,
    )


def render_review_load(report: ReviewLoadReport) -> str:
    rule = report.deadline
    lines = [
        f"# Review queue load by hour (SYNTHETIC lake): {report.candidate}",
        "",
        f"- Window: {report.start:%Y-%m-%d} .. {report.end:%Y-%m-%d} ({report.days} days), "
        "hours in Brasília time.",
        f"- Deadline: {rule.day_minutes} min by day ({rule.day_starts_at:02d}:00-"
        f"{rule.night_starts_at:02d}:00), {rule.night_minutes} min at night (ADR-0034).",
        f"- Assumed handling time {report.handle_minutes:g} min per case; target "
        f"{report.service_level:.0%} of held Pix decided by the deadline (Erlang C).",
        f"- Held Pix: {report.held_pix} ({report.legit_held_pix} legitimate); other reviews, "
        f"no deadline: {report.other_reviews}.",
        f"- Erlang C, analyst-hours per day: {report.analyst_hours_at_mean} at each hour's "
        f"mean, {report.analyst_hours_at_peak} to cover each hour's busiest day.",
    ]
    best = report.recommended_staff
    if report.staff_levels:
        lines.append(
            f"- Replay of the real arrivals: {best.analysts} analyst(s) on duty around the "
            f"clock meet {report.service_level:.0%} ({best.on_time_rate:.1%} on time)."
            if best
            else f"- Replay of the real arrivals: no staffing up to {MAX_REPLAYED_ANALYSTS} "
            f"meets {report.service_level:.0%}."
        )
        lines += [
            "",
            "## Replay: analysts on duty around the clock",
            "",
            "| Analysts | Held Pix on time | Expired | Legitimate customers expired |",
            "|---:|---:|---:|---:|",
        ]
        lines.extend(
            f"| {s.analysts} | {s.on_time_rate:.1%} | {s.expired} | {s.legit_expired} |"
            for s in report.staff_levels
        )
    staffed = [s.analysts for s in report.staff_levels]
    lines += [
        "",
        "## By hour",
        "",
        "| Hour | Deadline | Held Pix/day | Busiest day | Erlang (mean) | Erlang (busiest) "
        + "".join(f"| Expired ({n}) " for n in staffed)
        + "| Other reviews/day |",
        "|---:" * (7 + len(staffed)) + "|",
    ]
    lines.extend(
        f"| {h.hour:02d}h | {h.deadline_minutes} min | {h.held_pix_per_day:.2f} "
        f"| {h.held_pix_peak} | {h.analysts_at_mean} | {h.analysts_at_peak} "
        + "".join(f"| {n} " for n in h.expired_by_staff)
        + f"| {h.other_reviews_per_day:.2f} |"
        for h in report.hours
    )
    lines += [
        "",
        "Analysts are those needed for held Pix alone; the other reviews have no deadline "
        "and fill the remaining time. Expired (n): held Pix of that hour that expire in the "
        "replay with n analysts on duty.",
    ]
    return "\n".join(lines) + "\n"
