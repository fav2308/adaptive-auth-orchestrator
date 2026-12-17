"""Backtest source over the SYNTHETIC lake (ADR-0013, ADR-0017).

Events and ground-truth labels come from ``auth_events``; features are recomputed point in time
with the same code that feeds the online store (ADR-0015), so offline and online agree.
"""

from collections.abc import Collection
from datetime import datetime
from typing import Any

import duckdb

from orchestrator.adapters.lake_features import compute_snapshot
from orchestrator.adapters.lake_generator import row_to_event
from orchestrator.domain.features import FeatureSnapshot
from orchestrator.domain.sim_check import SimSignal
from orchestrator.ports.backtest import LabeledEvent

_EVENTS = """
SELECT * FROM auth_events
WHERE occurred_at >= $start AND occurred_at < $end
ORDER BY occurred_at, event_id
"""


class LakeBacktestSource:
    def __init__(self, connection: duckdb.DuckDBPyConnection) -> None:
        self._connection = connection

    def events(self, start: datetime, end: datetime) -> list[LabeledEvent]:
        cursor = self._connection.execute(_EVENTS, {"start": start, "end": end})
        names = [column[0] for column in cursor.description or ()]
        return [_labeled(dict(zip(names, row, strict=True))) for row in cursor.fetchall()]

    def features(
        self, as_of: datetime, subject_ids: Collection[str], device_ids: Collection[str]
    ) -> FeatureSnapshot:
        return compute_snapshot(
            self._connection, as_of, subject_ids=subject_ids, device_ids=device_ids
        )

    def span(self) -> tuple[datetime, datetime] | None:
        """First and last ``occurred_at`` of the labeled events, if any.

        A lake with exported decisions only has no labels: ``None``.
        """
        tables = self._connection.execute(
            "SELECT count(*) FROM information_schema.tables WHERE table_name = 'auth_events'"
        ).fetchone()
        if not tables or not tables[0]:
            return None
        row = self._connection.execute(
            "SELECT min(occurred_at), max(occurred_at) FROM auth_events"
        ).fetchone()
        if row is None or row[0] is None:
            return None
        return row[0], row[1]


def _labeled(row: dict[str, Any]) -> LabeledEvent:
    event, signals = row_to_event(row)
    return LabeledEvent(
        event=event,
        signals=signals,
        is_fraud=bool(row["label_is_fraud"]),
        scenario=str(row["label_scenario"]),
        attack_id=row["label_attack_id"],
        sim=_sim(row),
        face_enrolled=row.get("face_enrolled") is not False,
    )


def _sim(row: dict[str, Any]) -> SimSignal | None:
    """The carrier's answer; a lake from before ADR-0026 reads as "no change on record"."""
    if row.get("sim_check_up") is False:
        return None
    return SimSignal(days_since_change=row.get("sim_days_since_change"))
