"""``providers`` commands of the operator CLI: SLAs of the external providers (ADR-0030).

    python -m orchestrator.cli providers sla-report --lake data/lake [--fail-on-breach]
    python -m orchestrator.cli providers load-check --events 1000 --concurrency 50

Both only measure and report: nothing changes routing, timeouts or the cost ledger.
"""

import argparse
from pathlib import Path

from orchestrator.adapters.policy_registry_memory import (
    POLICIES_DIR,
    InMemoryPolicyRegistry,
    load_policy_file,
)
from orchestrator.adapters.sla_catalog_file import shipped_sla_catalogs
from orchestrator.application.load_check import render_markdown as render_load_check
from orchestrator.application.load_check import run_load_check, synthetic_events
from orchestrator.application.sla_report import DEFAULT_MIN_CALLS
from orchestrator.application.sla_report import build_report as build_sla_report
from orchestrator.application.sla_report import render_markdown as render_sla_report
from orchestrator.bootstrap import build_runtime
from orchestrator.config import get_settings
from orchestrator.domain.policy import Policy
from orchestrator.domain.policy_lifecycle import PolicySet
from orchestrator.infra.lake import open_lake


class SlaBreachAlertError(Exception):
    """The report printed, and the exit code (2) says a contract broke or the check failed."""

    def __init__(self, report: str, reason: str) -> None:
        super().__init__(reason)
        self.report = report


def add_provider_commands(groups: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    providers = groups.add_parser("providers", help="external providers and their SLAs")
    commands = providers.add_subparsers(dest="command", required=True)
    report = commands.add_parser(
        "sla-report",
        help="availability, latency, breaches and estimated credits per provider (from the lake)",
    )
    report.add_argument("--lake", type=Path, default=Path("data/lake"))
    report.add_argument("--month", help="only this month, YYYY-MM (UTC; default: every month)")
    report.add_argument(
        "--sla-version", help="judge against this contract (default: the one in force)"
    )
    report.add_argument(
        "--min-calls",
        type=int,
        default=DEFAULT_MIN_CALLS,
        help="months with fewer calls are shown but not judged",
    )
    report.add_argument(
        "--fail-on-breach", action="store_true", help="exit with code 2 when a contract broke"
    )
    report.add_argument("--json", type=Path, help="also write the full report as JSON")

    load = commands.add_parser(
        "load-check",
        help="decision p95 under SYNTHETIC load, simulators calibrated on the SLAs (in memory)",
    )
    load.add_argument("--events", type=int, default=1000)
    load.add_argument("--concurrency", type=int, default=50)
    load.add_argument("--profile", choices=("sla", "fixed"), default="sla")
    load.add_argument(
        "--latency-scale", type=float, default=1.0, help="above 1 simulates slow providers"
    )
    load.add_argument("--active", default="policy-v3", help="active policy version")
    load.add_argument(
        "--shadow", default="policy-v4", help="shadow policy version ('none': no shadow)"
    )
    load.add_argument("--json", type=Path, help="also write the result as JSON")


def _policy(version: str) -> Policy:
    path = POLICIES_DIR / f"{version}.toml"
    if not path.exists():
        msg = f"unknown policy {version!r} (files in {POLICIES_DIR})"
        raise ValueError(msg)
    return load_policy_file(path)


def _sla_report(args: argparse.Namespace) -> str:
    connection = open_lake(args.lake)
    try:
        report = build_sla_report(
            connection,
            shipped_sla_catalogs(),
            sla_version=args.sla_version,
            month=args.month,
            min_calls=args.min_calls,
        )
    finally:
        connection.close()
    if args.json:
        args.json.write_text(report.model_dump_json(indent=2) + "\n")
    output = render_sla_report(report)
    if args.fail_on_breach and report.breaches:
        raise SlaBreachAlertError(output, f"{report.breaches} SLA breaches")
    return output


async def _load_check(args: argparse.Namespace) -> str:
    if args.events < 1:
        msg = "--events must be at least 1"
        raise ValueError(msg)
    settings = get_settings().model_copy(
        update={"sim_latency_profile": args.profile, "sim_latency_scale": args.latency_scale}
    )
    shadow = None if args.shadow == "none" else _policy(args.shadow)
    policies = InMemoryPolicyRegistry(PolicySet(active=_policy(args.active), shadow=shadow))
    runtime = build_runtime(settings, policies=policies)
    result = await run_load_check(
        runtime.decisions,
        synthetic_events(args.events),
        concurrency=args.concurrency,
        budget_ms=settings.decision_timeout_ms,
    )
    if args.json:
        args.json.write_text(result.model_dump_json(indent=2) + "\n")
    output = render_load_check(result, profile=args.profile, scale=args.latency_scale)
    if not result.passed:
        raise SlaBreachAlertError(output, "decision p95 over budget or failed decisions")
    return output


async def run_providers(args: argparse.Namespace) -> str:
    if args.command == "sla-report":
        return _sla_report(args)
    return await _load_check(args)
