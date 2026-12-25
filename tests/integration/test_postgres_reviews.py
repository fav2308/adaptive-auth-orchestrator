"""Manual-review queue and verdicts on Postgres, and the `review` CLI end to end."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from orchestrator import cli
from orchestrator.adapters.agent_store_postgres import PostgresAgentStore
from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
from orchestrator.adapters.consumer_registry_memory import synthetic_registry
from orchestrator.adapters.llm_fake import FakeLlm
from orchestrator.adapters.postgres_store import (
    PostgresAuditLog,
    PostgresChallengeStore,
    PostgresCostLedger,
    PostgresDecisionJournal,
)
from orchestrator.adapters.price_catalog_memory import synthetic_price_catalog
from orchestrator.adapters.review_store_postgres import PostgresReviewStore
from orchestrator.agents.case_review import CaseReviewService, template_opinion
from orchestrator.agents.runtime import AgentRunner
from orchestrator.application.decision_explorer import DecisionExplorer
from orchestrator.application.llm_gateway import LlmGateway
from orchestrator.bootstrap import build_runtime
from orchestrator.domain.audit import DuplicateEntryError, verify_chain
from orchestrator.domain.budget import budget_period
from orchestrator.domain.decision_search import DecisionQuery
from orchestrator.domain.enums import UseCase
from orchestrator.domain.overview import day_start
from orchestrator.domain.review import Verdict
from tests.factories import make_event
from tests.review_helpers import CREDIT, SETTINGS

pytestmark = pytest.mark.integration


async def _decide(engine: AsyncEngine, **overrides: Any) -> Any:
    stores = (
        PostgresAuditLog(engine),
        PostgresCostLedger(engine),
        PostgresDecisionJournal(engine),
        PostgresChallengeStore(engine),
    )
    data: dict[str, Any] = {
        "context": CREDIT,
        "use_case": UseCase.CREDIT_REQUEST,
        "subject_id": "subj-demo-fraud-flag",
        "device_id": "dev-demo-emulator",
    }
    data.update(overrides)
    event = make_event(event_id=uuid4(), idempotency_key=str(uuid4()), **data)
    await build_runtime(SETTINGS, stores=stores).decisions.decide(event)
    return event.event_id


def _service(engine: AsyncEngine) -> CaseReviewService:
    consumers = synthetic_registry()
    store = PostgresAgentStore(engine)
    gateway = LlmGateway(
        client=FakeLlm(template_opinion),
        consumers=consumers,
        prices=synthetic_price_catalog(),
        journal=PostgresDecisionJournal(engine),
    )
    return CaseReviewService(
        audit=PostgresAuditLog(engine),
        reviews=PostgresReviewStore(engine),
        store=store,
        consumers=consumers,
        runner=AgentRunner(gateway=gateway, store=store),
    )


async def test_queue_opinion_and_verdict(engine: AsyncEngine) -> None:
    case = await _decide(engine)
    await _decide(engine, subject_id="subj-synthetic-0001", device_id="dev-x")
    service = _service(engine)
    assert [c.event_id for c in await service.queue()] == [case]
    suggested = await service.suggest(case, requested_by="analyst-01")
    verdict = await service.decide(case, Verdict.FRAUD, reviewer="analyst-02")
    assert verdict.opinion_proposal_id == suggested.proposal_id
    reviews = PostgresReviewStore(engine)
    assert await reviews.verdict_for(verdict.decision_audit_id) == verdict
    assert await service.queue() == []
    with pytest.raises(DuplicateEntryError):
        await reviews.record(verdict.model_copy(update={"verdict_id": uuid4()}))
    assert verify_chain(await PostgresAuditLog(engine).read())
    with pytest.raises(DBAPIError, match="append-only"):
        async with engine.begin() as conn:
            await conn.execute(text("UPDATE review_verdict SET verdict = 'legitimate'"))


def test_review_cli_on_postgres(
    engine: AsyncEngine,
    database_url: str,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio

    monkeypatch.setenv("AAO_LLM_BACKEND", "fake")
    cli.get_settings.cache_clear()
    try:
        url = ["--database-url", database_url]
        assert cli.main([*url, "prices", "seed", "--approved-by", "ops"]) == 0
        assert cli.main([*url, "consumers", "seed", "--approved-by", "ops"]) == 0
        case = asyncio.run(_decide(engine))
        capsys.readouterr()
        assert cli.main([*url, "review", "queue"]) == 0
        assert str(case) in capsys.readouterr().out
        assert cli.main([*url, "review", "suggest", str(case), "--by", "analyst-01"]) == 0
        assert "recommendation: fraud" in capsys.readouterr().out
        decide = [*url, "review", "decide", str(case), "--verdict", "fraud", "--by", "analyst-02"]
        assert cli.main(decide) == 0
        assert "agreed with the agent" in capsys.readouterr().out
    finally:
        cli.get_settings.cache_clear()


async def test_held_pix_deadlines_on_postgres(engine: AsyncEngine) -> None:
    """ADR-0034 step 2: queue order, the ``late`` column and the expiry on Postgres."""
    import dataclasses
    from datetime import timedelta

    from orchestrator.adapters.policy_registry_memory import InMemoryPolicyRegistry
    from orchestrator.application.review_status import REVIEW_EXPIRED
    from orchestrator.domain.pix_review import ReviewStatus
    from orchestrator.domain.policy_lifecycle import PolicySet
    from tests.unit.application.test_pix_limit import POLICY_V4, _pix
    from tests.unit.application.test_review_status import DAY, DUE

    audit = PostgresAuditLog(engine)
    stores = (audit, PostgresCostLedger(engine), PostgresDecisionJournal(engine))
    runtime = build_runtime(
        SETTINGS,
        stores=(*stores, PostgresChallengeStore(engine)),
        policies=InMemoryPolicyRegistry(PolicySet(active=POLICY_V4)),
        reviews=PostgresReviewStore(engine),
    )

    async def hold(at: Any, value: str = "1500.00") -> Any:
        decisions = dataclasses.replace(runtime.decisions, clock=lambda: at)
        event = _pix(value)
        await decisions.decide(event)
        return event.event_id

    await hold(DAY - timedelta(hours=5), "2000.00")  # step_up; counts toward the limit
    expired = await hold(DAY - timedelta(hours=5))  # due at 08:00 UTC
    credit = await _decide(engine)  # no deadline
    far = await hold(DAY + timedelta(minutes=5))
    near = await hold(DAY)
    service = dataclasses.replace(_service(engine), clock=lambda: DAY + timedelta(minutes=10))
    queue = await service.queue()
    assert [c.event_id for c in queue] == [near, far, expired, credit]
    assert queue[0].review_deadline == DUE

    late_at = DUE + timedelta(minutes=10)
    late = await dataclasses.replace(service, clock=lambda: late_at).decide(
        far, Verdict.LEGITIMATE, reviewer="analyst-01"
    )
    assert late.late
    assert await PostgresReviewStore(engine).verdict_for(late.decision_audit_id) == late

    assert runtime.reviews is not None
    status = dataclasses.replace(runtime.reviews, clock=lambda: late_at)
    assert (await status.status("pix-app", far)).status is ReviewStatus.EXPIRED
    for _ in range(2):
        view = await status.status("pix-app", near)
        assert view.status is ReviewStatus.EXPIRED
    expiries = [e for e in await audit.for_event(near) if e.type == REVIEW_EXPIRED]
    assert len(expiries) == 1
    assert verify_chain(await audit.read())


async def test_case_history_reads_the_subject_index(engine: AsyncEngine) -> None:
    earlier = await _decide(engine)  # the synthetic fraud-flag subject: held for review
    other = await _decide(engine, subject_id="subj-synthetic-0001", device_id="dev-x")
    case = await _decide(engine)
    audit = PostgresAuditLog(engine)
    ids = [e.event_id for e in await audit.for_subject("subj-demo-fraud-flag")]
    assert ids.index(case) < ids.index(earlier)  # most recent first
    assert other not in ids
    assert len(await audit.for_subject("subj-demo-fraud-flag", limit=1)) == 1

    history = await _service(engine).history(case, limit=50)
    by_id = {item.event_id: item for item in history.items}
    assert case not in by_id and other not in by_id
    assert by_id[earlier].same_device is True
    async with engine.connect() as conn:
        index = await conn.scalar(
            text("SELECT indexdef FROM pg_indexes WHERE indexname = 'ix_audit_event_subject'")
        )
    assert index is not None and "subject_id" in index


async def test_decision_search_and_trace_on_postgres(engine: AsyncEngine) -> None:
    flagged = await _decide(engine)
    clean = await _decide(engine, subject_id="subj-synthetic-0001", device_id="dev-x")
    explorer = DecisionExplorer(audit=PostgresAuditLog(engine), costs=PostgresCostLedger(engine))
    recent = (await explorer.search(DecisionQuery(), limit=2)).items
    assert [r.event_id for r in recent] == [str(clean), str(flagged)]
    page = await explorer.search(DecisionQuery(), before=recent[0].sequence, limit=1)
    assert [r.event_id for r in page.items] == [str(flagged)]

    held = (await explorer.search(DecisionQuery(outcome="manual_review"), limit=200)).items
    assert str(flagged) in {r.event_id for r in held}
    assert str(clean) not in {r.event_id for r in held}
    mine = next(r for r in held if r.event_id == str(flagged))
    assert mine.score is not None and mine.reason_codes
    at = datetime.fromisoformat(mine.decided_at)
    every_field = DecisionQuery(
        use_case="credit_request",
        consumer_id=mine.consumer_id,
        cost_center=mine.cost_center,
        outcome="manual_review",
        reason_code=mine.reason_codes[0],
        min_score=mine.score,
        max_score=mine.score,
        since=at - timedelta(seconds=1),
        until=at + timedelta(seconds=1),
    )
    assert str(flagged) in {r.event_id for r in (await explorer.search(every_field)).items}
    assert (await explorer.search(DecisionQuery(reason_code="NO_SUCH_CODE"))).items == ()

    trace = await explorer.trace(flagged)
    assert trace.cost_brl > 0 and trace.measured_ms is not None
    assert trace.other_costs == ()


async def test_decision_search_by_origin_mirrors_the_memory_log(engine: AsyncEngine) -> None:
    """ADR-0052 (5.8): app, scenario and other read the audit marker the same in both stores."""
    postgres, memory = PostgresAuditLog(engine), InMemoryAuditLog()
    markers: list[object] = [
        {"schema_version": "app-signals-v1", "source": "device", "scenario": None},
        {"schema_version": "app-signals-v1", "source": "scenario", "scenario": "travel"},
        None,
        {"source": "phone"},
        "device",
    ]
    for marker in markers:
        payload: dict[str, Any] = {"event": {}, "decision": {"outcome": "allow"}}
        if marker is not None:
            payload["app_signals"] = marker
        event_id = uuid4()
        for log in (postgres, memory):
            await log.append(
                audit_id=uuid4(),
                type="decision",
                event_id=event_id,
                payload=payload,
                timestamp=datetime.now(UTC),
            )
    for origin in ("app", "scenario", "other", None):
        query = DecisionQuery(origin=origin)  # type: ignore[arg-type]
        got = [e.event_id for e in await postgres.decisions(query)]
        want = [e.event_id for e in await memory.decisions(query)]
        assert got == want, origin
    assert [
        len(await postgres.decisions(DecisionQuery(origin=o))) for o in ("app", "scenario")
    ] == [
        1,
        1,
    ]


async def test_overview_queries_on_postgres(engine: AsyncEngine) -> None:
    """ADR-0046: outcome counts, passed challenges, daily spend and verdicts by window."""
    audit, costs = PostgresAuditLog(engine), PostgresCostLedger(engine)
    reviews = PostgresReviewStore(engine)
    start = datetime.now(UTC) - timedelta(seconds=1)
    flagged = await _decide(engine)
    await _decide(engine, subject_id="subj-synthetic-0001", device_id="dev-x")
    end = datetime.now(UTC) + timedelta(seconds=1)

    counts = await audit.outcome_counts(start, end)
    assert sum(counts.values()) == 2 and counts.get("manual_review", 0) >= 1
    assert await audit.outcome_counts(end, end + timedelta(hours=1)) == {}

    for before in ("pending", "passed"):
        await audit.append(
            audit_id=uuid4(),
            type="challenge_verify",
            event_id=uuid4(),
            payload={"status_before": before, "status_after": "passed"},
            timestamp=datetime.now(UTC),
        )
    assert await audit.passed_challenges(start, datetime.now(UTC) + timedelta(seconds=1)) == 1

    period = budget_period(end)
    by_day = await costs.daily_spend(period)
    by_center = await costs.spend_by_cost_center(period)
    assert sum(by_day.values()) == sum(by_center.values()) > 0
    # The cost explorer's grouping (ADR-0047) adds up to the same month.
    rows = await costs.daily_costs(period)
    assert sum(r.total_brl for r in rows) == sum(by_center.values())
    assert {r.day for r in rows} == set(by_day)
    assert all(r.events >= 1 for r in rows)
    assert all(budget_period(day_start(d)) == period for d in by_day)

    service = _service(engine)
    case = next(c for c in await service.queue(200) if c.event_id == flagged)
    await service.decide(case.event_id, Verdict.FRAUD, reviewer="analyst-demo")
    found = await reviews.verdicts(start, datetime.now(UTC) + timedelta(seconds=1))
    assert [v.event_id for v in found] == [flagged]
    assert await reviews.verdicts(start, start) == ()

    async with engine.connect() as conn:
        names = set((await conn.execute(text("SELECT indexname FROM pg_indexes"))).scalars().all())
    assert {"ix_audit_event_type_ts", "ix_cost_event_ts", "ix_review_verdict_decided_at"} <= names
