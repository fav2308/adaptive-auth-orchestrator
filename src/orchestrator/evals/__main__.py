"""``python -m orchestrator.evals run``: offline evals of the agents (ADR-0036).

    AAO_LLM_BACKEND=anthropic python -m orchestrator.evals run [--max-usd 5]

Runs by hand only: refused when ``CI`` is set with the real model. The real model needs your
own credential (``ant auth login``, or ``ANTHROPIC_API_KEY``); the cap in US dollars stops the
run before it could be passed. Each run is written to ``evals/runs/``; the first complete run
of the real model becomes ``evals/baseline.json`` and later runs are shown next to it.
"""

import argparse
import asyncio
import json
import os
import sys
import tempfile
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from orchestrator.adapters.llm_anthropic import AnthropicLlm
from orchestrator.adapters.llm_fake import FakeLlm
from orchestrator.bootstrap import fake_answer
from orchestrator.config import get_settings
from orchestrator.evals.dataset import build_lake
from orchestrator.evals.harness import (
    DEFAULT_EXPLAIN,
    DEFAULT_REVIEW,
    EvalSizes,
    failed_gates,
    run_evals,
)
from orchestrator.evals.report import render
from orchestrator.ports.llm import LlmClient

#: Product owner's cap per run (Phase 3 plan, decision 2). Raising it needs a new decision.
MAX_CAP_USD = Decimal(5)
RUNS_DIR = Path("evals/runs")
BASELINE = Path("evals/baseline.json")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m orchestrator.evals")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="run every agent over the eval cases")
    run.add_argument("--backend", choices=["fake", "anthropic"], help="default: AAO_LLM_BACKEND")
    run.add_argument("--max-usd", default=str(MAX_CAP_USD), help="cap of this run, at most 5")
    run.add_argument("--explain", type=int, default=DEFAULT_EXPLAIN, help="explainer cases")
    run.add_argument("--review", type=int, default=DEFAULT_REVIEW, help="reviewer cases")
    run.add_argument("--lake", type=Path, help="eval lake dir (default: a fresh temporary one)")
    run.add_argument("--out", type=Path, default=RUNS_DIR)
    run.add_argument("--baseline", type=Path, default=BASELINE)
    return parser


def _cap(text: str) -> Decimal:
    try:
        cap = Decimal(text)
    except InvalidOperation:
        cap = Decimal(-1)
    if not Decimal(0) < cap <= MAX_CAP_USD:
        msg = f"--max-usd must be above 0 and at most {MAX_CAP_USD}"
        raise ValueError(msg)
    return cap


def _client(backend: str) -> LlmClient:
    if backend == "fake":
        return FakeLlm(fake_answer)
    if os.environ.get("CI"):
        msg = "evals with the real model never run in CI (ADR-0036)"
        raise ValueError(msg)
    return AnthropicLlm(timeout_s=get_settings().llm_timeout_s)


async def _evaluate(args: argparse.Namespace, backend: str, llm: LlmClient) -> dict[str, Any]:
    sizes = EvalSizes(explain=args.explain, review=args.review)
    cap = _cap(args.max_usd)
    if args.lake is not None:
        build_lake(args.lake)
        return await run_evals(llm, args.lake, backend=backend, cap_usd=cap, sizes=sizes)
    with tempfile.TemporaryDirectory(prefix="aao-evals-") as tmp:
        lake = Path(tmp) / "lake"
        build_lake(lake)
        return await run_evals(llm, lake, backend=backend, cap_usd=cap, sizes=sizes)


def run(args: argparse.Namespace, *, now: datetime | None = None) -> tuple[str, list[str]]:
    """Run, save and render; returns the Markdown and the failed gates."""
    if args.explain < 0 or args.review < 0:
        msg = "--explain and --review must not be negative"
        raise ValueError(msg)
    backend = args.backend or get_settings().llm_backend
    if backend not in ("fake", "anthropic"):
        msg = "set --backend or AAO_LLM_BACKEND to fake or anthropic"
        raise ValueError(msg)
    report = asyncio.run(_evaluate(args, backend, _client(backend)))
    stamp = (now or datetime.now(UTC)).strftime("%Y%m%dT%H%M%SZ")
    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / f"{stamp}-{backend}.json"
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    failed = failed_gates(report)
    baseline = None
    notes = [f"run saved to {path}"]
    if args.baseline.is_file():
        baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
    elif backend == "anthropic" and not failed and not report["cost"]["capped"]:
        args.baseline.parent.mkdir(parents=True, exist_ok=True)
        args.baseline.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
        notes.append(f"first complete run of the real model: recorded as {args.baseline}")
    return "\n".join([render(report, baseline), "", *notes]), failed


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        output, failed = run(args)
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(output)
    if failed:
        print("FAILED gates: " + "; ".join(failed), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
