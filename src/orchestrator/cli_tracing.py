"""``tracing purge``: delete LLM traces older than the retention from Langfuse (ADR-0037).

    python -m orchestrator.cli tracing purge [--days 30]

Automatic retention is not part of the open-source self-hosted Langfuse, so run this daily
(cron, or ``make trace-purge``) while tracing is on.
"""

import argparse
from datetime import timedelta

from orchestrator.application.clock import Clock, utc_now
from orchestrator.bootstrap import llm_tracer
from orchestrator.config import Settings


def add_tracing_commands(groups: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    tracing = groups.add_parser("tracing", help="LLM traces in Langfuse (ADR-0037)")
    commands = tracing.add_subparsers(dest="command", required=True)
    purge = commands.add_parser("purge", help="delete traces older than the retention")
    purge.add_argument("--days", type=int, help="default: AAO_TRACE_RETENTION_DAYS (30)")


async def run_tracing(args: argparse.Namespace, settings: Settings, clock: Clock = utc_now) -> str:
    tracer = llm_tracer(settings)
    if tracer is None:
        msg = "tracing is off: set AAO_LANGFUSE_HOST and both AAO_LANGFUSE_*_KEY"
        raise ValueError(msg)
    days = settings.trace_retention_days if args.days is None else args.days
    if days < 1:
        msg = "--days must be at least 1"
        raise ValueError(msg)
    cutoff = clock() - timedelta(days=days)
    deleted = await tracer.purge(cutoff)
    return (
        f"asked Langfuse ({tracer.host}) to delete {deleted} trace(s) "
        f"started before {cutoff.isoformat()}"
    )
