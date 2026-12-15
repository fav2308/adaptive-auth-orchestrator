"""Risk assessment produced by the scorer (FR-3)."""

from pydantic import BaseModel, Field

from orchestrator.domain.primitives import FROZEN, ReasonCode, UnitInterval, VersionLabel
from orchestrator.domain.signals import Signals

MIN_SCORE = 0
MAX_SCORE = 100


class RiskAssessment(BaseModel):
    """Deterministic, explainable risk score. Higher means riskier.

    ``signals_snapshot`` keeps the exact inputs so the decision can be re-evaluated.
    """

    model_config = FROZEN

    score: int = Field(ge=MIN_SCORE, le=MAX_SCORE)
    confidence: UnitInterval
    reason_codes: tuple[ReasonCode, ...] = ()
    signals_snapshot: Signals
    scorer_version: VersionLabel
