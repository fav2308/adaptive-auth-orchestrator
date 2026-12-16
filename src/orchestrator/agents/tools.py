"""Read-only tools an agent's graph can call (ADR-0019).

A tool is built only from read ports, so no tool can change a decision, a policy or a fact.
Lake tools never see ``label_*`` columns (the reader hides them).
"""

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from pydantic import JsonValue

from orchestrator.ports.lake_reader import LakeReader, LakeReadError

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


__all__ = ["AgentTool", "LakeReadError", "lake_tools"]
