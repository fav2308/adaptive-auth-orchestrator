"""Port: deterministic pattern detectors over the lake (ADR-0035).

Detectors read what production would see: never the ``label_*`` ground truth.
"""

from datetime import datetime
from typing import Protocol

from orchestrator.domain.enums import UseCase
from orchestrator.domain.patterns import Finding, PatternThresholds


class PatternSource(Protocol):
    def scan(
        self, use_case: UseCase, start: datetime, end: datetime, thresholds: PatternThresholds
    ) -> list[Finding]:
        """Findings of every detector over ``use_case`` events in ``[start, end)``, numbered
        ``F1``, ``F2``... in detector order."""
        ...
