"""Read-only tools an agent's graph can call (ADR-0019).

A tool is built only from read ports, so no tool can change a decision, a policy or a fact.
Lake tools never see ``label_*`` columns (the reader hides them). The backtest tool replays
labeled history through a candidate policy and returns aggregate metrics only.
"""

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from pydantic import JsonValue

from orchestrator.application.backtest import Backtester, Candidate, Metrics, Scorer
from orchestrator.domain.enums import UseCase
from orchestrator.domain.patterns import PatternThresholds
from orchestrator.domain.policy import Policy
from orchestrator.ports.lake_reader import LakeReader, LakeReadError
from orchestrator.ports.pattern_source import PatternSource

ToolFn = Callable[..., Awaitable[JsonValue]]


@dataclass(frozen=True, slots=True)
class AgentTool:
    name: str
    description: str
    fn: ToolFn
    #: Argument name -> description, for prompts and the docs.
    params: Mapping[str, str] = field(default_factory=dict)


def lake_tools(reader: LakeReader) -> dict[str, AgentTool]:
    """``lake_schema``, ``lake_rows`` and ``lake_count_by`` over a read-only lake reader."""

    async def lake_schema() -> JsonValue:
        schema = await asyncio.to_thread(reader.schema)
        return {table: list(columns) for table, columns in schema.items()}

    async def lake_rows(
        table: str,
        filters: Mapping[str, Any] | None = None,
        columns: list[str] | None = None,
        limit: int = 20,
    ) -> JsonValue:
        rows = await asyncio.to_thread(
            reader.rows, table, filters=filters, columns=columns, limit=limit
        )
        return list(rows)

    async def lake_count_by(
        table: str,
        group_by: list[str],
        filters: Mapping[str, Any] | None = None,
        limit: int = 20,
    ) -> JsonValue:
        rows = await asyncio.to_thread(
            reader.count_by, table, group_by, filters=filters, limit=limit
        )
        return list(rows)

    tools = (
        AgentTool(
            "lake_schema",
            "Tables of the lake and their readable columns.",
            lake_schema,
        ),
        AgentTool(
            "lake_rows",
            "Rows of a lake table where every filter column equals its value.",
            lake_rows,
            {
                "table": "table name",
                "filters": "column -> value (equality)",
                "columns": "columns to return (default: all readable)",
                "limit": "1..100 rows (default 20)",
            },
        ),
        AgentTool(
            "lake_count_by",
            "Row counts of a lake table per group, largest first.",
            lake_count_by,
            {
                "table": "table name",
                "group_by": "columns to group by",
                "filters": "column -> value (equality)",
                "limit": "1..100 groups (default 20)",
            },
        ),
    )
    return {tool.name: tool for tool in tools}


#: The metrics a backtest tool returns per segment (aggregates only, no event or id).
BACKTEST_METRICS = (
    "events",
    "fraud_events",
    "legit_events",
    "fraud_allowed",
    "attacks",
    "attacks_intercepted",
    "fraud_stopped",
    "attacks_stopped",
    "fraud_stop_rate",
    "attack_stop_rate",
    "fraud_intercept_rate",
    "attack_intercept_rate",
    "legit_friction_rate",
    "legit_mean_friction",
    "legit_denied",
    "legit_review",
    "fraud_value_allowed_brl",
    "fraud_value_unstopped_brl",
    "cost_per_1k_events_brl",
)


def metrics_view(metrics: Metrics) -> dict[str, JsonValue]:
    data = metrics.model_dump(mode="json")
    return {key: data[key] for key in BACKTEST_METRICS}


@dataclass(frozen=True, slots=True)
class BacktestWindow:
    start: datetime
    end: datetime
    priced_at: datetime
    refresh: timedelta = timedelta(days=1)


def backtest_tools(
    backtester: Backtester, scorer: Scorer, window: BacktestWindow
) -> dict[str, AgentTool]:
    """``backtest``: one policy over a fixed window with a fixed scorer, as aggregates."""

    async def backtest(policy: Mapping[str, Any], use_case: str) -> JsonValue:
        candidate = Candidate(scorer, Policy.model_validate(policy))
        report = await asyncio.to_thread(
            backtester.run,
            (candidate,),
            window.start,
            window.end,
            refresh=window.refresh,
            priced_at=window.priced_at,
        )
        (result,) = report.candidates
        segment = result.by_use_case.get(use_case)
        return {
            "policy_version": result.policy_version,
            "scorer_version": result.scorer_version,
            "start": report.start.isoformat(),
            "end": report.end.isoformat(),
            "overall": metrics_view(result.overall),
            "use_case": metrics_view(segment) if segment is not None else None,
        }

    tool = AgentTool(
        "backtest",
        "Replay the labeled history window through a policy; aggregate metrics only.",
        backtest,
        {"policy": "a full policy document", "use_case": "the use case to slice"},
    )
    return {tool.name: tool}


@dataclass(frozen=True, slots=True)
class ScanWindow:
    start: datetime
    end: datetime
    thresholds: PatternThresholds = field(default_factory=PatternThresholds)


def pattern_tools(source: PatternSource, window: ScanWindow) -> dict[str, AgentTool]:
    """``pattern_scan``: the deterministic detectors over one use case and a fixed window."""

    async def pattern_scan(use_case: str) -> JsonValue:
        findings = await asyncio.to_thread(
            source.scan, UseCase(use_case), window.start, window.end, window.thresholds
        )
        return {
            "start": window.start.isoformat(),
            "end": window.end.isoformat(),
            "use_case": use_case,
            "thresholds": window.thresholds.model_dump(mode="json"),
            "findings": [f.model_dump(mode="json") for f in findings],
        }

    tool = AgentTool(
        "pattern_scan",
        "Run the fixed pattern detectors (no labels) over one use case of the window.",
        pattern_scan,
        {"use_case": "the use case to scan"},
    )
    return {tool.name: tool}


__all__ = [
    "BACKTEST_METRICS",
    "AgentTool",
    "BacktestWindow",
    "LakeReadError",
    "ScanWindow",
    "backtest_tools",
    "lake_tools",
    "metrics_view",
    "pattern_tools",
]
