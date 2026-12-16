"""Port: labeled history for the backtest (ADR-0017).

Labels (ground truth) are read here, by the evaluation, and never by features or scorers.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from orchestrator.domain.events import AuthEvent
from orchestrator.domain.features import FeatureSnapshot
from orchestrator.domain.signals import Signals


@dataclass(frozen=True)
class LabeledEvent:
    """An event, the signals the orchestrator saw, and what it really was."""

    event: AuthEvent
    signals: Signals
    is_fraud: bool
    scenario: str
    attack_id: str | None = None


class BacktestSource(Protocol):
    def events(self, start: datetime, end: datetime) -> Sequence[LabeledEvent]:
        """Events with ``start <= occurred_at < end``, in time order."""
        ...

    def features(
        self, as_of: datetime, subject_ids: Collection[str], device_ids: Collection[str]
    ) -> FeatureSnapshot:
        """Features as they were at ``as_of`` (only events before it), for these ids."""
        ...
