"""``patterns``: deterministic detectors and the pattern investigator agent (ADR-0035).

    python -m orchestrator.cli patterns scan --use-case pix [--lake data/lake] [--days 30]
    python -m orchestrator.cli patterns investigate --use-case pix --by analyst-01

``scan`` runs the detectors only: no model, no cost, no database. ``investigate`` also asks
the model for hypotheses (needs ``AAO_LLM_BACKEND`` = fake or anthropic and Postgres for the
consumer registry, prices and the agent store); it is billed to the internal
``risk-platform`` consumer, and its report is a proposal that changes nothing.
"""

import argparse
from pathlib import Path

import duckdb

from orchestrator.adapters.agent_store_postgres import PostgresAgentStore
from orchestrator.adapters.consumer_registry_postgres import (
    PostgresConsumerRegistry,
    PostgresConsumerRepository,
)
from orchestrator.adapters.lake_backtest import LakeBacktestSource
from orchestrator.adapters.pattern_scan_duckdb import DuckDbPatternSource
from orchestrator.adapters.postgres_store import PostgresDecisionJournal
from orchestrator.adapters.price_catalog_postgres import (
    PostgresPriceCatalog,
    PostgresPriceRepository,
)
from orchestrator.agents.pattern_investigator import Investigation, PatternInvestigatorService
from orchestrator.agents.runtime import AgentRunner
from orchestrator.agents.tools import ScanWindow, pattern_tools
from orchestrator.application.clock import utc_now
from orchestrator.application.llm_gateway import LlmGateway
from orchestrator.bootstrap import llm_tracer
from orchestrator.cli_optimize import lake_window
from orchestrator.config import Settings
from orchestrator.domain.agents import RunTrigger
from orchestrator.domain.enums import UseCase
from orchestrator.domain.patterns import Finding, PatternThresholds
from orchestrator.infra.db import create_engine
from orchestrator.infra.lake import open_lake
from orchestrator.ports.llm import LlmClient


def add_pattern_commands(groups: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    patterns = groups.add_parser("patterns", help="abuse patterns in the lake (ADR-0035)")
    commands = patterns.add_subparsers(dest="command", required=True)
    scan = commands.add_parser("scan", help="run the deterministic detectors (no model)")
    investigate = commands.add_parser(
        "investigate", help="detectors plus the investigator agent's hypotheses (a proposal)"
    )
    for command in (scan, investigate):
        command.add_argument("--use-case", required=True, choices=[u.value for u in UseCase])
        command.add_argument("--lake", type=Path, default=Path("data/lake"))
        command.add_argument("--days", type=int, default=30, help="last N days of the lake")
    investigate.add_argument("--by", required=True, help="who asks (no e-mail: a username)")
    investigate.add_argument(
        "--scheduled", action="store_true", help="record the run as scheduled, not on demand"
    )


def _window(
    connection: duckdb.DuckDBPyConnection, days: int
) -> tuple[ScanWindow, DuckDbPatternSource]:
    window = lake_window(LakeBacktestSource(connection), days, utc_now())
    scan = ScanWindow(start=window.start, end=window.end, thresholds=PatternThresholds())
    return scan, DuckDbPatternSource(connection)


def run_scan(args: argparse.Namespace) -> str:
    connection = open_lake(args.lake)
    try:
        window, source = _window(connection, args.days)
        use_case = UseCase(args.use_case)
        findings = source.scan(use_case, window.start, window.end, window.thresholds)
    finally:
        connection.close()
    header = (
        f"{use_case.value}: {window.start:%Y-%m-%d} .. {window.end:%Y-%m-%d}, "
        f"{len(findings)} finding(s)"
    )
    return "\n".join([header, *(_finding(f) for f in findings)])


async def run_investigate(
    args: argparse.Namespace, url: str, settings: Settings, llm: LlmClient | None
) -> str:
    if llm is None:
        msg = "set AAO_LLM_BACKEND to fake or anthropic to run the pattern investigator"
        raise ValueError(msg)
    connection = open_lake(args.lake)
    engine = create_engine(url)
    try:
        window, source = _window(connection, args.days)
        consumers = PostgresConsumerRegistry(PostgresConsumerRepository(engine))
        await consumers.refresh()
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
        runner = AgentRunner(
            gateway=gateway,
            store=PostgresAgentStore(engine),
            tools=pattern_tools(source, window),
        )
        result = await PatternInvestigatorService(consumers=consumers, runner=runner).investigate(
            UseCase(args.use_case),
            requested_by=args.by,
            trigger=RunTrigger.SCHEDULED if args.scheduled else RunTrigger.ON_DEMAND,
        )
    finally:
        await engine.dispose()
        connection.close()
    return format_investigation(result)


def _finding(finding: Finding) -> str:
    examples = ", ".join(str(e.get("ref", e.get("day"))) for e in finding.examples)
    return (
        f"{finding.finding_id} [{finding.detector}] {finding.title} · {finding.events} events "
        f"· e.g. {examples}"
    )


def format_investigation(result: Investigation) -> str:
    lines = [
        f"{result.use_case.value}: {result.start:%Y-%m-%d} .. {result.end:%Y-%m-%d}, "
        f"{len(result.findings)} finding(s), {len(result.hypotheses)} hypothesis(es)",
        *(_finding(f) for f in result.findings),
        f"summary: {result.summary}",
    ]
    for number, h in enumerate(result.hypotheses, start=1):
        lines += [
            f"H{number} ({h.confidence}, {', '.join(h.finding_ids)}): {h.title}",
            f"   {h.explanation}",
            f"   next: {h.suggested_action}",
        ]
    lines.append(
        f"run {result.run_id} · proposal {result.proposal_id} · {result.llm_calls} model "
        f"call(s), R$ {result.cost_brl}. A proposal: nothing was changed."
    )
    return "\n".join(lines)
