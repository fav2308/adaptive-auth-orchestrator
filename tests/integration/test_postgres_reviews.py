"""Manual-review queue and verdicts on Postgres, and the `review` CLI end to end."""

from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from orchestrator import cli
from orchestrator.adapters.agent_store_postgres import PostgresAgentStore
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
from orchestrator.application.llm_gateway import LlmGateway
from orchestrator.bootstrap import build_runtime
from orchestrator.domain.audit import DuplicateEntryError, verify_chain
from orchestrator.domain.enums import UseCase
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
