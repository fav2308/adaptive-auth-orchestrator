"""Read-only lake access for agents over DuckDB (ADR-0019).

Queries are built from the lake's own schema: table and column names must be visible columns
(never ``label_*``) and every value is a bound parameter, so a tool argument can neither
reach the ground truth nor inject SQL. The connection only has views over Parquet files.
"""

from collections.abc import Mapping, Sequence
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

import duckdb
from pydantic import JsonValue

from orchestrator.infra.lake import open_lake
from orchestrator.ports.lake_reader import LABEL_PREFIX, MAX_ROWS, FilterValue, LakeReadError


class DuckDbLakeReader:
    def __init__(self, connection: duckdb.DuckDBPyConnection) -> None:
        self._connection = connection
        self._schema = {
            table: [
                str(row[0])
                for row in connection.execute(f'DESCRIBE "{table}"').fetchall()
                if not str(row[0]).startswith(LABEL_PREFIX)
            ]
            for (table,) in connection.execute(
                "SELECT view_name FROM duckdb_views() WHERE NOT internal ORDER BY view_name"
            ).fetchall()
        }

    @classmethod
    def open(cls, root: Path) -> "DuckDbLakeReader":
        return cls(open_lake(root))

    def schema(self) -> dict[str, list[str]]:
        return {table: list(columns) for table, columns in self._schema.items()}

    def rows(
        self,
        table: str,
        *,
        filters: Mapping[str, FilterValue] | None = None,
        columns: Sequence[str] | None = None,
        limit: int = 20,
    ) -> list[dict[str, JsonValue]]:
        visible = self._columns(table)
        selected = list(columns) if columns else visible
        self._check(table, selected)
        where, params = self._where(table, filters)
        names = ", ".join(_quote(c) for c in selected)
        sql = f"SELECT {names} FROM {_quote(table)}{where} LIMIT {_limit(limit)}"  # noqa: S608
        return self._fetch(sql, params)

    def count_by(
        self,
        table: str,
        group_by: Sequence[str],
        *,
        filters: Mapping[str, FilterValue] | None = None,
        limit: int = 20,
    ) -> list[dict[str, JsonValue]]:
        if not group_by:
            msg = "group_by needs at least one column"
            raise LakeReadError(msg)
        self._check(table, group_by)
        where, params = self._where(table, filters)
        keys = ", ".join(_quote(c) for c in group_by)
        sql = (
            f"SELECT {keys}, count(*) AS row_count FROM {_quote(table)}{where} "  # noqa: S608
            f"GROUP BY {keys} ORDER BY row_count DESC, {keys} LIMIT {_limit(limit)}"
        )
        return self._fetch(sql, params)

    def _columns(self, table: str) -> list[str]:
        if table not in self._schema:
            msg = f"unknown table {table!r}; known: {', '.join(self._schema)}"
            raise LakeReadError(msg)
        return self._schema[table]

    def _check(self, table: str, columns: Sequence[str]) -> None:
        visible = set(self._columns(table))
        unknown = [c for c in columns if c not in visible]
        if unknown:
            msg = f"columns not readable in {table}: {', '.join(map(repr, unknown))}"
            raise LakeReadError(msg)

    def _where(
        self, table: str, filters: Mapping[str, FilterValue] | None
    ) -> tuple[str, list[FilterValue]]:
        if not filters:
            return "", []
        self._check(table, list(filters))
        for value in filters.values():
            if not isinstance(value, str | int | bool):
                msg = f"filter values must be text, integer or boolean, not {type(value).__name__}"
                raise LakeReadError(msg)
        clause = " AND ".join(f"CAST({_quote(c)} AS VARCHAR) = ?" for c in filters)
        params: list[FilterValue] = [_text(v) for v in filters.values()]
        return f" WHERE {clause}", params

    def _fetch(self, sql: str, params: list[FilterValue]) -> list[dict[str, JsonValue]]:
        cursor = self._connection.cursor()
        try:
            result = cursor.execute(sql, params)
            names = [d[0] for d in result.description or ()]
            return [
                {name: _json(value) for name, value in zip(names, row, strict=True)}
                for row in result.fetchall()
            ]
        finally:
            cursor.close()


def _quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _limit(limit: int) -> int:
    if not 1 <= limit <= MAX_ROWS:
        msg = f"limit must be between 1 and {MAX_ROWS}"
        raise LakeReadError(msg)
    return limit


def _text(value: FilterValue) -> str:
    # Compared as text so one filter works for any column type (``true``, ``42``, ids).
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _json(value: Any) -> JsonValue:
    if value is None or isinstance(value, bool | int | float | str):
        return value
    if isinstance(value, Decimal | UUID):
        return str(value)
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, list | tuple):
        return [_json(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _json(v) for k, v in value.items()}
    return str(value)
