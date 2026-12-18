"""Overview service per role (ADR-0046), over the in-memory stores. SYNTHETIC."""

from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from orchestrator.application.clock import utc_now
from orchestrator.application.operations import FinopsService
from orchestrator.application.overview import OverviewService
from orchestrator.application.review_status import ReviewStatusUnavailableError
from orchestrator.domain.budget import budget_period
from orchestrator.domain.enums import Outcome
from orchestrator.domain.review import ReviewVerdict, Verdict
from tests.review_helpers import ReviewEnv


def _service(env: ReviewEnv, *, reviews: bool = True) -> OverviewService:
    finops = FinopsService(costs=env.costs, consumers=env.runtime.finops.consumers, agents=None)
    return OverviewService(
        audit=env.audit,
        costs=env.costs,
        finops=finops,
        reviews=env.reviews if reviews else None,
    )


async def _passed_challenge(env: ReviewEnv, status_before: str = "pending") -> None:
    await env.audit.append(
        audit_id=uuid4(),
        type="challenge_verify",
        event_id=uuid4(),
        payload={"status_before": status_before, "status_after": "passed"},
        timestamp=utc_now(),
    )


async def test_analyst_overview_counts_queue_verdicts_and_outcomes() -> None:
    env = ReviewEnv(None)
    flagged, _ = await env.decide()
    await env.decide()
    await env.decide(subject_id="subj-synthetic-0001", device_id="dev-synthetic-0001")
    case = (await env.reviews.pending(10))[0]
    await env.reviews.record(
        ReviewVerdict(
            verdict_id=uuid4(),
            event_id=case.event_id,
            decision_audit_id=case.audit_id,
            consumer_id="credit-app",
            verdict=Verdict.FRAUD,
            reviewer="analyst-demo",
            decided_at=utc_now(),
        )
    )

    overview = await _service(env).analyst(days=1)
    assert overview.queue.pending == 1
    assert overview.queue.no_deadline == 1  # credit requests have no Pix deadline
    assert overview.verdicts.verdicts == 1 and overview.verdicts.by_verdict[Verdict.FRAUD] == 1
    assert overview.verdicts.agreement_rate is None  # no agent opinion was seen
    assert overview.decisions.total == 3
    assert overview.decisions.by_outcome[Outcome.MANUAL_REVIEW] == 2
    assert str(flagged) not in overview.model_dump_json()
    assert "subj-" not in overview.model_dump_json()

    with pytest.raises(ReviewStatusUnavailableError):
        await _service(env, reviews=False).analyst()


async def test_finops_overview_spend_burn_and_north_star() -> None:
    env = ReviewEnv(None)
    await env.decide(subject_id="subj-synthetic-0001", device_id="dev-synthetic-0001")
    await env.decide()
    await _passed_challenge(env)
    await _passed_challenge(env, status_before="passed")  # not a new pass: not counted

    overview = await _service(env).finops_month()
    now = utc_now()
    assert overview.period == budget_period(now)
    spent = sum((await env.costs.spend_by_cost_center(overview.period)).values(), Decimal(0))
    assert spent > 0
    assert overview.spent_brl == spent
    assert sum((d.spent_brl for d in overview.days), Decimal(0)) == spent
    assert overview.decisions.total == 2
    star = overview.north_star
    assert star.challenges_passed == 1
    assert star.secured == star.frictionless + 1
    assert star.secured_per_brl == (Decimal(star.secured) / spent).quantize(Decimal("0.0001"))
    assert overview.burn.days_elapsed == len(overview.days)

    previous = budget_period(now.replace(day=1) - timedelta(days=1))
    past = await _service(env).finops_month(previous)
    assert past.spent_brl == 0 and past.decisions.total == 0
    assert past.burn.days_elapsed == past.burn.days_in_month
