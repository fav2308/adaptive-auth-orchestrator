"""Port: read-only view of the lake for agents (ADR-0019).

Ground truth (``label_*`` columns) is invisible here: an agent must reason from what
production would see, and evals measure it against the labels it never read.
"""

from collections.abc import Mapping, Sequence
from typing import Protocol

from pydantic import JsonValue

#: Columns with this prefix are ground truth and never reach an agent.
LABEL_PREFIX = "label_"
MAX_ROWS = 100

FilterValue = str | int | bool


class LakeReadError(ValueError):
    """Unknown table or column, or a request outside the reader's limits."""


class LakeReader(Protocol):
    def schema(self) -> dict[str, list[str]]:
        """Visible columns per table (``label_*`` excluded)."""
        ...

    def rows(
        self,
        table: str,
        *,
        filters: Mapping[str, FilterValue] | None = None,
        columns: Sequence[str] | None = None,
        limit: int = 20,
    ) -> list[dict[str, JsonValue]]:
        """Rows matching every ``column = value`` filter, at most ``MAX_ROWS``."""
        ...

    def count_by(
        self,
        table: str,
        group_by: Sequence[str],
        *,
        filters: Mapping[str, FilterValue] | None = None,
        limit: int = 20,
    ) -> list[dict[str, JsonValue]]:
        """Row counts per group, largest first, at most ``MAX_ROWS`` groups."""
        ...
