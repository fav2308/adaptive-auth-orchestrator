"""Decision explorer (ADR-0045): search the audit trail, read one decision's trace."""

from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from orchestrator.agents.explainer import DecisionNotFoundError
from orchestrator.application.decision_explorer import DecisionExplorer
from orchestrator.domain.decision_search import DecisionQuery
from tests.review_helpers import ReviewEnv


async def _env() -> tuple[ReviewEnv, DecisionExplorer, list[str]]:
    env = ReviewEnv(None)
    flagged, _ = await env.decide()  # emulator + fraud flag: manual review
    clean, _ = await env.decide(subject_id="subj-synthetic-0001", device_id="dev-synthetic-0001")
    third, _ = await env.decide()
    return (
        env,
        DecisionExplorer(audit=env.audit, costs=env.costs),
        [str(flagged), str(clean), str(third)],
    )


async def test_search_filters_and_pages_most_recent_first() -> None:
    _, explorer, (flagged, clean, third) = await _env()
    page = await explorer.search(DecisionQuery())
    assert [r.event_id for r in page.items] == [third, clean, flagged]
    assert page.next_before is None

    first = await explorer.search(DecisionQuery(), limit=2)
    assert [r.event_id for r in first.items] == [third, clean]
    assert first.next_before == first.items[-1].sequence
    rest = await explorer.search(DecisionQuery(), before=first.next_before, limit=2)
    assert [r.event_id for r in rest.items] == [flagged]
    assert rest.next_before is None

    review = await explorer.search(DecisionQuery(outcome="manual_review"))
    assert {r.event_id for r in review.items} == {flagged, third}
    assert all(r.outcome == "manual_review" for r in review.items)
    code = review.items[0].reason_codes[0]
    assert {r.event_id for r in (await explorer.search(DecisionQuery(reason_code=code))).items} >= {
        flagged
    }
    high = review.items[0].score
    assert high is not None
    scored = await explorer.search(DecisionQuery(min_score=high, max_score=high))
    assert all(r.score == high for r in scored.items) and scored.items
    none = await explorer.search(DecisionQuery(use_case="pix"))
    assert none.items == ()


async def test_search_by_time_and_rows_without_ids() -> None:
    _, explorer, _ = await _env()
    latest = (await explorer.search(DecisionQuery(), limit=1)).items[0]
    moment = datetime.fromisoformat(latest.decided_at)
    after = await explorer.search(DecisionQuery(since=moment + timedelta(seconds=1)))
    assert after.items == ()
    before = await explorer.search(DecisionQuery(until=moment + timedelta(seconds=1)))
    assert len(before.items) == 3
    dumped = latest.model_dump_json()
    assert "subj-" not in dumped and "dev-" not in dumped
    assert latest.cost_brl is not None and latest.cost_brl > 0
    assert latest.latency_ms is not None
    assert latest.consumer_id and latest.cost_center and latest.use_case == "credit_request"


async def test_trace_has_stages_with_time_and_the_billed_costs() -> None:
    env, explorer, (flagged, _, _) = await _env()
    trace = await explorer.trace(UUID(flagged))
    assert [s.stage for s in trace.stages][:4] == ["enrichment", "scoring", "policy", "rules"]
    assert all(s.latency_ms is not None and s.latency_ms >= 0 for s in trace.stages)
    assert trace.measured_ms is not None
    providers = trace.stages[0].steps
    assert len(providers) >= 2
    assert all(p.latency_ms is not None for p in providers)
    billed = await env.costs.for_event(UUID(flagged))
    assert trace.cost_brl == sum((c.cost_brl for c in billed), Decimal(0))
    assert trace.cost_brl == sum((s.cost_brl for s in trace.stages), Decimal(0))
    assert trace.other_costs == ()
    assert trace.outcome == "manual_review"
    assert trace.required_assurance in {"none", "low", "substantial", "high"}
    assert trace.stages[1].steps[0].facts["score"] == trace.score
    assert trace.stages[3].steps[-1].name == "factor"
    dumped = trace.model_dump_json()
    assert "subj-" not in dumped and "dev-demo" not in dumped


async def test_trace_of_an_unknown_event() -> None:
    _, explorer, _ = await _env()
    with pytest.raises(DecisionNotFoundError):
        await explorer.trace(uuid4())
