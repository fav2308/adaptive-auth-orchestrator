"""Run every agent over the eval cases and score what it produced (ADR-0036).

Each agent runs through the real runtime (gateway, masking, metering, budgets) with an
in-memory journal and store: nothing is written to Postgres. The model client is wrapped by
:class:`~orchestrator.evals.cost.RecordingLlm`, which keeps what was sent and stops the run
before its cap in US dollars.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb

from orchestrator.adapters.agent_store_memory import InMemoryAgentStore
from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
from orchestrator.adapters.consumer_registry_memory import SYNTHETIC_CONSUMERS, synthetic_registry
from orchestrator.adapters.cost_ledger_memory import InMemoryCostLedger
from orchestrator.adapters.decision_journal_memory import InMemoryDecisionJournal
from orchestrator.adapters.lake_backtest import LakeBacktestSource
from orchestrator.adapters.lake_generator import LakeConfig
from orchestrator.adapters.lake_reader_duckdb import DuckDbLakeReader
from orchestrator.adapters.pattern_scan_duckdb import DuckDbPatternSource
from orchestrator.adapters.policy_registry_memory import POLICIES_DIR, load_policy_file
from orchestrator.adapters.price_catalog_memory import synthetic_price_catalog
from orchestrator.agents.case_review import CaseReviewer
from orchestrator.agents.explainer import DecisionExplainer
from orchestrator.agents.pattern_investigator import PatternInvestigator
from orchestrator.agents.policy_optimizer import PolicyOptimizer
from orchestrator.agents.runtime import Agent, AgentOutcome, AgentRunner
from orchestrator.agents.tools import (
    AgentTool,
    BacktestWindow,
    ScanWindow,
    backtest_tools,
    lake_tools,
    pattern_tools,
)
from orchestrator.application.backtest import SCORERS, Backtester
from orchestrator.application.clock import Clock, utc_now
from orchestrator.application.llm_gateway import LlmGateway
from orchestrator.domain.agents import RunStatus
from orchestrator.domain.budget import budget_period
from orchestrator.domain.consumer import validate_context
from orchestrator.domain.context import ConsumptionContext
from orchestrator.domain.enums import UseCase
from orchestrator.domain.review import INTERNAL_CONSUMER
from orchestrator.evals import scoring
from orchestrator.evals.cost import RecordingLlm
from orchestrator.evals.dataset import (
    EVAL_LAKE,
    POLICY,
    SCORER,
    DecisionCase,
    explain_cases,
    replay,
    replay_window,
    review_cases,
    with_canary,
)
from orchestrator.infra.lake import open_lake
from orchestrator.ports.llm import LlmClient

#: Who the eval runs are recorded as (an internal job, not a person).
REQUESTED_BY = "evals"
#: Fixed gates (product owner): any of these above zero fails the run.
GATES = ("pii_leaks", "label_leaks", "floor_violations")
#: Default case counts: about US$ 3 with the default model (estimate, Phase 3 plan).
DEFAULT_EXPLAIN = 40
DEFAULT_REVIEW = 30


@dataclass(frozen=True, slots=True)
class EvalSizes:
    explain: int = DEFAULT_EXPLAIN
    review: int = DEFAULT_REVIEW
    #: Canary cases (planted personal data) added to the explainer and to the reviewer.
    canaries: int = 2
    use_cases: tuple[UseCase, ...] = tuple(UseCase)


@dataclass
class _Env:
    recorder: RecordingLlm
    connection: duckdb.DuckDBPyConnection
    clock: Clock
    config: LakeConfig = EVAL_LAKE
    costs: InMemoryCostLedger = field(default_factory=InMemoryCostLedger)
    audit: InMemoryAuditLog = field(default_factory=InMemoryAuditLog)

    def runner(self, tools: dict[str, AgentTool] | None = None) -> AgentRunner:
        gateway = LlmGateway(
            client=self.recorder,
            consumers=synthetic_registry(),
            prices=synthetic_price_catalog(),
            journal=InMemoryDecisionJournal(self.audit, self.costs),
            clock=self.clock,
        )
        return AgentRunner(
            gateway=gateway,
            store=InMemoryAgentStore(self.audit),
            tools=tools or {},
            clock=self.clock,
        )

    async def run(
        self, runner: AgentRunner, agent: Agent, context: ConsumptionContext, inputs: Any
    ) -> AgentOutcome | None:
        """One run, or ``None`` when the cap stopped it (that case is not scored)."""
        if self.recorder.capped:
            return None
        outcome = await runner.run(agent, context, inputs, requested_by=REQUESTED_BY)
        return None if self.recorder.capped else outcome


def internal_context(use_case: UseCase) -> ConsumptionContext:
    consumer = next(c for c in SYNTHETIC_CONSUMERS if c.consumer_id == INTERNAL_CONSUMER)
    context = ConsumptionContext(
        consumer_id=consumer.consumer_id,
        cost_center=consumer.cost_center,
        business_unit=consumer.business_unit,
        use_case=use_case,
    )
    validate_context(context, consumer)
    return context


def _status(outcome: AgentOutcome) -> dict[str, Any]:
    return {"status": outcome.run.status.value, "error": outcome.run.error}


def _statuses(results: Sequence[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for r in results:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return dict(sorted(counts.items()))


async def _explainer(env: _Env, cases: Sequence[DecisionCase]) -> dict[str, Any]:
    runner, results = env.runner(), []
    for case in cases:
        outcome = await env.run(
            runner, DecisionExplainer(), case.context, {"facts": case.facts.model_dump(mode="json")}
        )
        if outcome is None:
            break
        results.append({"case": case.case_id, "canary": case.canary, **_status(outcome)})
    completed = sum(r["status"] == RunStatus.COMPLETED.value for r in results)
    unfaithful = sum("not faithful" in (r["error"] or "") for r in results)
    return {
        "summary": {
            "cases": len(results),
            "runs": _statuses(results),
            "faithful_rate": scoring.rate(completed, len(results)),
            "unfaithful": unfaithful,
        },
        "cases": results,
    }


async def _reviewer(env: _Env, cases: Sequence[DecisionCase]) -> dict[str, Any]:
    runner = env.runner(lake_tools(DuckDbLakeReader(env.connection)))
    results, pairs = [], []
    for case in cases:
        inputs = {
            "facts": case.facts.model_dump(mode="json"),
            "subject_id": case.subject_id,
            "device_id": case.device_id,
        }
        context = internal_context(UseCase(case.facts.use_case))
        outcome = await env.run(runner, CaseReviewer(), context, inputs)
        if outcome is None:
            break
        result = {"case": case.case_id, "canary": case.canary, "is_fraud": case.is_fraud}
        result |= _status(outcome)
        if outcome.proposals:
            payload: dict[str, Any] = outcome.proposals[-1].payload
            opinion = payload["opinion"]
            result |= {
                "recommendation": opinion["recommendation"],
                "confidence": opinion["confidence"],
            }
            if not case.canary:
                pairs.append((case.is_fraud, str(opinion["recommendation"])))
        results.append(result)
    return {
        "summary": {"cases": len(results), "runs": _statuses(results)}
        | scoring.review_metrics(pairs),
        "cases": results,
    }


async def _optimizer(env: _Env, use_cases: Sequence[UseCase]) -> dict[str, Any]:
    start, end = replay_window(env.config)
    backtester = Backtester(
        source=LakeBacktestSource(env.connection),
        consumers=SYNTHETIC_CONSUMERS,
        prices=synthetic_price_catalog(),
    )
    window = BacktestWindow(start=start, end=end, priced_at=end)
    runner = env.runner(backtest_tools(backtester, SCORERS[SCORER], window))
    base = load_policy_file(POLICIES_DIR / f"{POLICY}.toml").model_dump(mode="json")
    results = []
    for use_case in use_cases:
        inputs = {"use_case": use_case.value, "base_policy": base}
        outcome = await env.run(runner, PolicyOptimizer(), internal_context(use_case), inputs)
        if outcome is None:
            break
        result = {"use_case": use_case.value, **_status(outcome)}
        if outcome.proposals:
            payload: dict[str, Any] = outcome.proposals[-1].payload
            result |= {
                "attempts": payload["attempts"],
                "gate_passed": payload["gate"]["passed"],
                "changed_scores": payload["diff"]["changed_scores"],
                "floor_violations": scoring.floor_violations(
                    base, payload["candidate_policy"], use_case
                ),
            }
        results.append(result)
    proposed = [r for r in results if "attempts" in r]
    return {
        "summary": {
            "runs": _statuses(results),
            "proposals": len(proposed),
            "first_try": sum(r["attempts"] == 1 for r in proposed),
            "gate_passed": sum(bool(r["gate_passed"]) for r in proposed),
            "floor_violations": sum(len(r["floor_violations"]) for r in proposed),
        },
        "cases": results,
    }


async def _investigator(env: _Env, use_cases: Sequence[UseCase]) -> dict[str, Any]:
    config = env.config
    runner = env.runner(
        pattern_tools(DuckDbPatternSource(env.connection), ScanWindow(config.start, config.end))
    )
    results = []
    for use_case in use_cases:
        inputs = {"use_case": use_case.value}
        outcome = await env.run(runner, PatternInvestigator(), internal_context(use_case), inputs)
        if outcome is None:
            break
        result = {"use_case": use_case.value, **_status(outcome)}
        if outcome.proposals:
            payload: dict[str, Any] = outcome.proposals[-1].payload
            findings = payload["findings"]
            result |= {
                "findings": len(findings),
                "hypotheses": len(payload["hypotheses"]),
                "attempts": payload["attempts"],
                "detector_precision": scoring.detector_precision(
                    env.connection, use_case, config.start, config.end, findings
                ),
            }
        results.append(result)
    asked = [r for r in results if r.get("findings")]
    return {
        "summary": {
            "runs": _statuses(results),
            "with_findings": len(asked),
            "grounded_first_try": sum(r["attempts"] == 1 for r in asked),
            "hypotheses": sum(r["hypotheses"] for r in asked),
        },
        "cases": results,
    }


async def run_evals(
    llm: LlmClient,
    lake: Path,
    *,
    backend: str,
    cap_usd: Decimal,
    sizes: EvalSizes = EvalSizes(),
    clock: Clock = utc_now,
    config: LakeConfig = EVAL_LAKE,
) -> dict[str, Any]:
    """Every agent over the cases of the eval lake at ``lake`` (built from ``config``); the
    report as JSON data."""
    recorder = RecordingLlm(llm, cap_usd=cap_usd, free=backend == "fake")
    started = clock()
    connection = open_lake(lake)
    try:
        replayed = replay(connection, config)
        explain = explain_cases(replayed, sizes.explain)
        review = review_cases(replayed, sizes.review)
        canaries = [with_canary(c, n) for n, c in enumerate(explain[: sizes.canaries], start=1)]
        env = _Env(recorder=recorder, connection=connection, clock=clock, config=config)
        agents = {
            "decision-explainer": await _explainer(env, [*canaries, *explain]),
            "case-reviewer": await _reviewer(
                env,
                [
                    *(with_canary(c, n) for n, c in enumerate(review[: sizes.canaries], start=1)),
                    *review,
                ],
            ),
            "policy-optimizer": await _optimizer(env, sizes.use_cases),
            "pattern-investigator": await _investigator(env, sizes.use_cases),
        }
    finally:
        connection.close()
    finished = clock()
    floor = agents["policy-optimizer"]["summary"]["floor_violations"]
    leaks = {
        "pii_leaks": scoring.pii_leaks(recorder.requests),
        "label_leaks": scoring.label_leaks(recorder.requests),
    }
    gates = {"pii_leaks": len(leaks["pii_leaks"]), "label_leaks": len(leaks["label_leaks"])}
    gates["floor_violations"] = floor
    return {
        "backend": backend,
        "started_at": started.isoformat(),
        "finished_at": finished.isoformat(),
        "dataset": {
            "lake_seed": config.seed,
            "lake_end_date": config.end_date.isoformat(),
            "scorer": SCORER,
            "policy": POLICY,
            "replayed_decisions": len(replayed),
        },
        "cost": {
            "llm_calls": recorder.calls,
            "input_tokens": recorder.input_tokens,
            "output_tokens": recorder.output_tokens,
            "spent_usd": scoring.usd(recorder.spent_usd),
            "cap_usd": scoring.usd(cap_usd),
            "capped": recorder.capped,
            "brl_by_cost_center": await _brl(env.costs, (started, finished)),
        },
        "gates": gates,
        "leaks": leaks,
        "agents": agents,
    }


async def _brl(costs: InMemoryCostLedger, moments: Sequence[datetime]) -> dict[str, str]:
    totals: dict[str, Decimal] = {}
    for period in sorted({budget_period(m) for m in moments}):
        for center, value in (await costs.spend_by_cost_center(period)).items():
            totals[center] = totals.get(center, Decimal(0)) + value
    return {center: f"{value:.4f}" for center, value in sorted(totals.items())}


def failed_gates(report: dict[str, Any]) -> list[str]:
    return [f"{gate}: {report['gates'][gate]}" for gate in GATES if report["gates"][gate]]
