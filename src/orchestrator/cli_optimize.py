"""``policies optimize``: the policy optimizer agent (ADR-0022).

    python -m orchestrator.cli policies optimize --use-case login --by analyst-01 \\
        [--lake data/lake] [--base policy-v1] [--days 14] [--scorer rules-v1]

Needs ``AAO_LLM_BACKEND`` = fake or anthropic and a lake with labeled events. Billed to the
internal ``risk-platform`` consumer. A candidate that does not lower fraud interception is
registered as a **draft** by ``policy-optimizer``; shadowing and activation stay with a human
(``policies shadow|activate <version> --approved-by``).
"""

import argparse
from datetime import UTC, datetime, time, timedelta
from pathlib import Path

from orchestrator.adapters.agent_store_postgres import PostgresAgentStore
from orchestrator.adapters.consumer_registry_memory import SYNTHETIC_CONSUMERS
from orchestrator.adapters.consumer_registry_postgres import (
    PostgresConsumerRegistry,
    PostgresConsumerRepository,
)
from orchestrator.adapters.lake_backtest import LakeBacktestSource
from orchestrator.adapters.policy_registry_postgres import PostgresPolicyRepository
from orchestrator.adapters.postgres_store import PostgresDecisionJournal
from orchestrator.adapters.price_catalog_memory import synthetic_price_catalog
from orchestrator.adapters.price_catalog_postgres import (
    PostgresPriceCatalog,
    PostgresPriceRepository,
)
from orchestrator.agents.policy_optimizer import Optimization, PolicyOptimizerService
from orchestrator.agents.runtime import AgentRunner
from orchestrator.agents.tools import BacktestWindow, backtest_tools
from orchestrator.application.backtest import SCORERS, Backtester
from orchestrator.application.clock import utc_now
from orchestrator.application.llm_gateway import LlmGateway
from orchestrator.bootstrap import llm_tracer
from orchestrator.config import Settings
from orchestrator.domain.agents import RunTrigger
from orchestrator.domain.enums import UseCase
from orchestrator.infra.db import create_engine
from orchestrator.infra.lake import open_lake
from orchestrator.ports.llm import LlmClient


def add_optimize_command(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    optimize = commands.add_parser(
        "optimize", help="ask the policy optimizer for a draft (never shadows or activates)"
    )
    optimize.add_argument("--use-case", required=True, choices=[u.value for u in UseCase])
    optimize.add_argument("--by", required=True, help="who asks (no e-mail: a username)")
    optimize.add_argument("--lake", type=Path, default=Path("data/lake"))
    optimize.add_argument("--base", help="policy version to start from (default: the active)")
    optimize.add_argument("--days", type=int, default=14, help="last N days of the lake")
    optimize.add_argument("--scorer", default="rules-v1", choices=sorted(SCORERS))
    optimize.add_argument(
        "--scheduled", action="store_true", help="record the run as scheduled, not on demand"
    )


def lake_window(source: LakeBacktestSource, days: int, priced_at: datetime) -> BacktestWindow:
    """The last ``days`` whole UTC days of labeled events in the lake."""
    if days < 1:
        msg = "--days must be at least 1"
        raise ValueError(msg)
    span = source.span()
    if span is None:
        msg = "no labeled events (auth_events) in the lake"
        raise ValueError(msg)
    first, last = (datetime.combine(t.astimezone(UTC).date(), time(), tzinfo=UTC) for t in span)
    end = last + timedelta(days=1)
    start = max(end - timedelta(days=days), first)
    return BacktestWindow(start=start, end=end, priced_at=priced_at)


async def run_optimize(
    args: argparse.Namespace, url: str, settings: Settings, llm: LlmClient | None
) -> str:
    if llm is None:
        msg = "set AAO_LLM_BACKEND to fake or anthropic to run the policy optimizer"
        raise ValueError(msg)
    connection = open_lake(args.lake)
    engine = create_engine(url)
    try:
        source = LakeBacktestSource(connection)
        window = lake_window(source, args.days, utc_now())
        backtester = Backtester(
            source=source, consumers=SYNTHETIC_CONSUMERS, prices=synthetic_price_catalog()
        )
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
            tools=backtest_tools(backtester, SCORERS[args.scorer], window),
        )
        service = PolicyOptimizerService(
            drafts=PostgresPolicyRepository(engine), consumers=consumers, runner=runner
        )
        result = await service.optimize(
            UseCase(args.use_case),
            requested_by=args.by,
            base_version=args.base,
            trigger=RunTrigger.SCHEDULED if args.scheduled else RunTrigger.ON_DEMAND,
        )
    finally:
        await engine.dispose()
        connection.close()
    return format_optimization(result)


_SHOWN = (
    "fraud_stop_rate",
    "attack_stop_rate",
    "fraud_intercept_rate",
    "attack_intercept_rate",
    "legit_friction_rate",
    "legit_mean_friction",
    "fraud_value_allowed_brl",
    "fraud_value_unstopped_brl",
    "cost_per_1k_events_brl",
)


def format_optimization(result: Optimization) -> str:
    diff = result.diff
    lines = [
        f"{result.use_case.value}: {result.base_version} -> {result.candidate.version} "
        f"({diff['changed_scores']} scores change: {diff['stricter_scores']} stricter, "
        f"{diff['looser_scores']} looser)",
        "bands before: " + _bands(diff["before"]),
        "bands after:  " + _bands(diff["after"]),
        f"rationale: {result.rationale}",
    ]
    if result.expected_effect:
        lines.append(f"expected effect: {result.expected_effect}")
    lines.append(f"| metric ({result.use_case.value}) | baseline | candidate |")
    lines.append("|---|---|---|")
    before, after = result.baseline.get("use_case") or {}, result.metrics.get("use_case") or {}
    lines += [f"| {key} | {before.get(key)} | {after.get(key)} |" for key in _SHOWN]
    if result.regressions:
        lines.append("NOT submitted (security regression): " + "; ".join(result.regressions))
    elif result.registered:
        lines.append(
            f"registered as draft {result.candidate.version}. Review it, then "
            f"`policies shadow {result.candidate.version} --approved-by <you>`."
        )
    else:
        lines.append(f"draft {result.candidate.version} was already registered (unchanged)")
    lines.append(f"run {result.run_id} · proposal {result.proposal_id}")
    return "\n".join(lines)


def _bands(bands: list[dict[str, object]]) -> str:
    return ", ".join(f"≤{b['max_score']} {b['outcome']}" for b in bands)
