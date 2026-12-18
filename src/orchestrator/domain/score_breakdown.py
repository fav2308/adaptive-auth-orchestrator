"""How a recorded score was made, rule by rule (ADR-0044).

The primary scorer is deterministic (ADR-0002): the event and the ``signals_snapshot`` of a
decision give the same points again. The breakdown is recomputed at read time, never stored,
and is shown only when it reproduces the recorded score and reason codes exactly; otherwise
(an unknown scorer version, or any difference) there is no breakdown rather than a wrong one.
"""

from pydantic import BaseModel

from orchestrator.domain.events import AuthEvent
from orchestrator.domain.primitives import FROZEN
from orchestrator.domain.risk import MAX_SCORE, RiskAssessment
from orchestrator.domain.scoring import RULES_V1, ScoringRules, contributions

#: Scorers whose points can be recomputed from a decision's snapshot, by version.
REPRODUCIBLE: dict[str, ScoringRules] = {RULES_V1.version: RULES_V1}


class ScoreContribution(BaseModel):
    model_config = FROZEN

    reason_code: str
    points: int


class ScoreBreakdown(BaseModel):
    model_config = FROZEN

    scorer_version: str
    #: Rules that fired with points, in the scorer's order.
    contributions: tuple[ScoreContribution, ...]
    #: Sum of the points before the cap.
    raw_total: int
    #: The recorded score: ``min(raw_total, cap)``.
    score: int
    cap: int
    capped: bool


def breakdown(event: AuthEvent, assessment: RiskAssessment) -> ScoreBreakdown | None:
    """The points behind ``assessment``, or ``None`` when they cannot be reproduced."""
    rules = REPRODUCIBLE.get(assessment.scorer_version)
    if rules is None:
        return None
    fired = [
        (code, points)
        for code, points in contributions(event, assessment.signals_snapshot, rules)
        if points > 0
    ]
    raw_total = sum(points for _, points in fired)
    recomputed = min(raw_total, MAX_SCORE)
    if (
        recomputed != assessment.score
        or tuple(code for code, _ in fired) != assessment.reason_codes
    ):
        return None
    return ScoreBreakdown(
        scorer_version=assessment.scorer_version,
        contributions=tuple(ScoreContribution(reason_code=c, points=p) for c, p in fired),
        raw_total=raw_total,
        score=assessment.score,
        cap=MAX_SCORE,
        capped=raw_total > MAX_SCORE,
    )
