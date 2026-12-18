"""Overview metrics per role (ADR-0046): pure functions over recorded data. SYNTHETIC."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
from orchestrator.domain.audit import AuditEntry
from orchestrator.domain.enums import Outcome
from orchestrator.domain.overview import (
    burn,
    days_elapsed,
    finops_overview,
    north_star,
    outcome_mix,
    queue_health,
    spend_days,
    verdict_stats,
    window,
)
from orchestrator.domain.review import ReviewVerdict, Verdict

# 2026-12-18 15:00 in Brasília (UTC-3).
NOW = datetime(2026, 12, 18, 18, 0, tzinfo=UTC)


async def _cases(*deadlines: datetime | None) -> list[AuditEntry]:
    log = InMemoryAuditLog()
    entries = []
    for i, deadline in enumerate(deadlines):
        payload: dict[str, object] = {"decision": {"outcome": "manual_review"}}
        if deadline is not None:
            payload["review_deadline"] = deadline.isoformat()
        entries.append(
            await log.append(
                audit_id=uuid4(),
                type="decision",
                event_id=uuid4(),
                payload=payload,  # type: ignore[arg-type]
                timestamp=NOW - timedelta(hours=len(deadlines) - i),
            )
        )
    return entries


async def test_queue_health_counts_deadlines() -> None:
    cases = await _cases(
        NOW + timedelta(minutes=2),  # urgent
        NOW + timedelta(minutes=30),  # live
        NOW - timedelta(minutes=1),  # passed
        None,
    )
    health = queue_health(cases, NOW)
    assert (health.pending, health.live_deadline, health.urgent) == (4, 2, 1)
    assert (health.passed_deadline, health.no_deadline, health.truncated) == (1, 1, False)
    assert health.oldest_decided_at == NOW - timedelta(hours=4)
    assert queue_health(cases, NOW, limit=4).truncated
    empty = queue_health([], NOW)
    assert empty.pending == 0 and empty.oldest_decided_at is None


def _verdict(
    at: datetime, verdict: Verdict, agent: Verdict | None, *, late: bool = False
) -> ReviewVerdict:
    return ReviewVerdict(
        verdict_id=uuid4(),
        event_id=uuid4(),
        decision_audit_id=uuid4(),
        consumer_id="credit-app",
        verdict=verdict,
        reviewer="analyst-demo",
        opinion_proposal_id=uuid4() if agent else None,
        agent_recommendation=agent,
        decided_at=at,
        late=late,
    )


def test_verdict_stats_agreement_and_days() -> None:
    since, until = window(NOW, 3)
    assert since == datetime(2026, 12, 16, 3, 0, tzinfo=UTC)  # 16th, midnight in Brasília
    verdicts = [
        _verdict(NOW - timedelta(days=2), Verdict.FRAUD, Verdict.FRAUD),
        _verdict(NOW - timedelta(hours=1), Verdict.LEGITIMATE, Verdict.FRAUD, late=True),
        _verdict(NOW, Verdict.LEGITIMATE, None),
    ]
    stats = verdict_stats(verdicts, since, until)
    assert (stats.verdicts, stats.with_opinion, stats.agreed, stats.late) == (3, 2, 1, 1)
    assert stats.agreement_rate == Decimal("0.5000")
    assert stats.by_verdict == {Verdict.LEGITIMATE: 2, Verdict.FRAUD: 1, Verdict.INCONCLUSIVE: 0}
    assert [d.day for d in stats.days] == [
        date(2026, 12, 16),
        date(2026, 12, 17),
        date(2026, 12, 18),
    ]
    assert [(d.verdicts, d.with_opinion, d.agreed) for d in stats.days] == [
        (1, 1, 1),
        (0, 0, 0),
        (2, 1, 0),
    ]
    assert verdict_stats([], since, until).agreement_rate is None
    assert verdict_stats(verdicts, since, until, limit=3).truncated


def test_outcome_mix_has_every_outcome() -> None:
    mix = outcome_mix({"allow": 7, "deny": 1, "something_else": 4})
    assert mix.total == 8
    assert mix.by_outcome[Outcome.STEP_UP] == 0 and mix.by_outcome[Outcome.ALLOW] == 7


def test_days_elapsed_and_burn() -> None:
    assert days_elapsed("2026-12", NOW) == (18, 31)
    assert days_elapsed("2026-11", NOW) == (30, 30)
    assert days_elapsed("2027-01", NOW) == (0, 31)
    # Midnight in Brasília on Dec 1st is 03:00 UTC: the month has begun.
    assert days_elapsed("2026-12", datetime(2026, 12, 1, 3, 0, tzinfo=UTC)) == (1, 31)

    running = burn(Decimal("180"), Decimal("500"), "2026-12", NOW)
    assert running.per_day_brl == Decimal("10.0000")
    assert running.projected_brl == Decimal("310.0000")
    assert running.projected_pct == Decimal("62.00") and not running.projected_over_budget
    hot = burn(Decimal("360"), Decimal("500"), "2026-12", NOW)
    assert hot.projected_over_budget and hot.projected_pct == Decimal("124.00")
    closed = burn(Decimal("90"), None, "2026-11", NOW)
    assert closed.projected_brl == Decimal("90.0000") and closed.projected_pct is None
    assert not closed.projected_over_budget
    future = burn(Decimal("0"), Decimal("100"), "2027-01", NOW)
    assert future.per_day_brl == 0 and future.projected_brl == 0


def test_spend_days_fill_the_elapsed_month_with_zeros() -> None:
    days = spend_days("2026-12", NOW, {date(2026, 12, 2): Decimal("1.5")})
    assert len(days) == 18
    assert days[1].spent_brl == Decimal("1.5000") and days[0].spent_brl == 0


def test_north_star_and_finops_overview() -> None:
    mix = outcome_mix({"allow": 6, "step_up": 3, "deny": 1})
    star = north_star(mix, challenges_passed=2, spent=Decimal("4"))
    assert (star.secured, star.frictionless, star.challenges_passed) == (8, 6, 2)
    assert star.secured_per_brl == Decimal("2.0000")
    assert star.cost_per_secured_brl == Decimal("0.5000")
    nothing = north_star(outcome_mix({}), 0, Decimal(0))
    assert nothing.secured_per_brl is None and nothing.cost_per_secured_brl is None

    overview = finops_overview(
        period="2026-12",
        now=NOW,
        spent=Decimal("4"),
        budget=Decimal("100"),
        by_day={date(2026, 12, 18): Decimal("4")},
        outcomes={"allow": 6, "step_up": 3, "deny": 1},
        challenges_passed=2,
    )
    assert overview.consumed_pct == Decimal("4.00")
    assert overview.frictionless_rate == Decimal("0.6000")
    assert overview.days[-1].spent_brl == Decimal("4.0000")
    assert overview.north_star == star
    unbudgeted = finops_overview(
        period="2026-12",
        now=NOW,
        spent=Decimal("0"),
        budget=Decimal("0"),
        by_day={},
        outcomes={},
        challenges_passed=0,
    )
    assert unbudgeted.consumed_pct is None and unbudgeted.frictionless_rate is None
    assert unbudgeted.burn.projected_pct is None
