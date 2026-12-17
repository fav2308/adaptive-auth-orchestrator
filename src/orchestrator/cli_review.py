"""``review`` commands of the operator CLI: the manual-review queue (ADR-0021).

    python -m orchestrator.cli review queue
    python -m orchestrator.cli review suggest <event_id> --by analyst-01 [--lake data/lake]
    python -m orchestrator.cli review decide <event_id> --verdict fraud --by analyst-01

``suggest`` runs the case-review agent (needs ``AAO_LLM_BACKEND`` = fake or anthropic) and is
billed to the internal ``risk-platform`` consumer. ``decide`` records the human verdict, which
is final and append-only.
"""

import argparse
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID

from orchestrator.adapters.agent_store_postgres import PostgresAgentStore
from orchestrator.adapters.consumer_registry_postgres import (
    PostgresConsumerRegistry,
    PostgresConsumerRepository,
)
from orchestrator.adapters.lake_reader_duckdb import DuckDbLakeReader
from orchestrator.adapters.postgres_store import PostgresAuditLog, PostgresDecisionJournal
from orchestrator.adapters.price_catalog_postgres import (
    PostgresPriceCatalog,
    PostgresPriceRepository,
)
from orchestrator.adapters.review_store_postgres import PostgresReviewStore
from orchestrator.agents.case_review import CaseReviewService, PendingCase, SuggestedOpinion
from orchestrator.agents.runtime import AgentRunner
from orchestrator.agents.tools import lake_tools
from orchestrator.application.llm_gateway import LlmGateway
from orchestrator.bootstrap import llm_tracer
from orchestrator.config import Settings
from orchestrator.domain.review import ReviewVerdict, Verdict
from orchestrator.infra.db import create_engine
from orchestrator.ports.llm import LlmClient


def add_review_commands(groups: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    review = groups.add_parser("review", help="manual-review queue (human in the loop)")
    commands = review.add_subparsers(dest="command", required=True)
    queue = commands.add_parser("queue", help="manual_review decisions waiting for a verdict")
    queue.add_argument("--limit", type=int, default=20)
    suggest = commands.add_parser("suggest", help="ask the case-review agent for an opinion")
    suggest.add_argument("event_id", type=UUID)
    suggest.add_argument("--by", required=True, help="who asks (no e-mail: a username)")
    suggest.add_argument("--lake", type=Path, help="lake with history (optional)")
    suggest.add_argument("--refresh", action="store_true", help="ignore a cached opinion")
    decide = commands.add_parser("decide", help="record the verdict (final, append-only)")
    decide.add_argument("event_id", type=UUID)
    decide.add_argument("--verdict", required=True, choices=[v.value for v in Verdict])
    decide.add_argument("--by", required=True, help="reviewer (no e-mail: a username)")
    decide.add_argument("--notes", help="free text; personal data is masked")


@asynccontextmanager
async def review_service(
    url: str, settings: Settings, llm: LlmClient | None, lake: Path | None = None
) -> AsyncIterator[CaseReviewService]:
    engine = create_engine(url)
    try:
        consumers = PostgresConsumerRegistry(PostgresConsumerRepository(engine))
        await consumers.refresh()
        audit = PostgresAuditLog(engine)
        store = PostgresAgentStore(engine)
        runner = None
        if llm is not None:
            prices = PostgresPriceCatalog(PostgresPriceRepository(engine))
            await prices.refresh()
            gateway = LlmGateway(
                client=llm,
                consumers=consumers,
                prices=prices,
                journal=PostgresDecisionJournal(engine),
                timeout_s=settings.llm_timeout_s,
                tracer=llm_tracer(settings),
                tracer_timeout_s=settings.langfuse_timeout_s,
            )
            tools = lake_tools(DuckDbLakeReader.open(lake)) if lake else {}
            runner = AgentRunner(gateway=gateway, store=store, tools=tools)
        yield CaseReviewService(
            audit=audit,
            reviews=PostgresReviewStore(engine),
            store=store,
            consumers=consumers,
            runner=runner,
        )
    finally:
        await engine.dispose()


async def run_review(
    args: argparse.Namespace, url: str, settings: Settings, llm: LlmClient | None
) -> str:
    lake = getattr(args, "lake", None)
    async with review_service(
        url, settings, llm if args.command == "suggest" else None, lake
    ) as service:
        if args.command == "queue":
            cases = await service.queue(args.limit)
            return "\n".join(format_case(c) for c in cases) or "no cases waiting for review"
        if args.command == "suggest":
            if llm is None:
                msg = "set AAO_LLM_BACKEND to fake or anthropic to ask for an opinion"
                raise ValueError(msg)
            return format_opinion(
                await service.suggest(args.event_id, requested_by=args.by, refresh=args.refresh)
            )
        verdict = await service.decide(
            args.event_id, Verdict(args.verdict), reviewer=args.by, notes=args.notes
        )
        return format_verdict(verdict)


def format_case(case: PendingCase) -> str:
    opinion = (
        f"{case.opinion.recommendation.value} ({case.opinion.confidence})"
        if case.opinion
        else "no opinion"
    )
    return (
        f"{case.event_id}\t{case.decided_at.isoformat()}\t{case.consumer_id}\t{case.use_case}\t"
        f"score={case.score}\t{','.join(case.reason_codes) or '-'}\tagent={opinion}"
        + (f"\tdue={case.review_deadline.isoformat()}" if case.review_deadline else "")
    )


def format_opinion(suggested: SuggestedOpinion) -> str:
    opinion = suggested.opinion
    lines = [
        f"event {suggested.case.event_id} ({suggested.case.use_case}, "
        f"score {suggested.case.score})",
        f"recommendation: {opinion.recommendation.value} (confidence {opinion.confidence})"
        + (" [cached]" if suggested.cached else ""),
        f"rationale: {opinion.rationale}",
        "evidence:",
        *(f"  - [{e.source}] {e.fact}" for e in opinion.evidence),
        f"run {suggested.run_id} · proposal {suggested.proposal_id}",
        "This is a suggestion; record the verdict with `review decide`.",
    ]
    return "\n".join(lines)


def format_verdict(verdict: ReviewVerdict) -> str:
    agreed = {True: "agreed with the agent", False: "disagreed with the agent", None: "no opinion"}
    return (
        f"verdict {verdict.verdict.value} recorded for event {verdict.event_id} by "
        f"{verdict.reviewer} ({agreed[verdict.agreed_with_agent]})"
        + (" after the deadline: the held Pix stays denied" if verdict.late else "")
    )
