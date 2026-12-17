"""Manual review of cases with a human in the loop (Phase 3 step 9, ADR-0021).

A ``manual_review`` decision waits in the queue until a person records a verdict. The
case-review agent may suggest an opinion with evidence first; it never decides. The verdict
is an append-only fact with the reviewer's name, and it becomes a ground-truth label (lake
column ``label_verdict``), never visible to agents.
"""

from datetime import datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from orchestrator.domain.pii import find_pii
from orchestrator.domain.primitives import FROZEN, Identifier

#: Internal consumer billed for review opinions (Phase 3 decision 3).
INTERNAL_CONSUMER = "risk-platform"


class Verdict(StrEnum):
    LEGITIMATE = "legitimate"
    FRAUD = "fraud"
    INCONCLUSIVE = "inconclusive"


class EvidenceItem(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    #: ``decision``: the recorded decision's facts; ``history``: the lake's aggregates.
    source: Literal["decision", "history"]
    fact: str = Field(min_length=1, max_length=300)


class CaseOpinion(BaseModel):
    """The agent's structured suggestion. Unknown keys are ignored."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    recommendation: Verdict
    confidence: Literal["low", "medium", "high"]
    rationale: str = Field(min_length=1, max_length=1200)
    evidence: tuple[EvidenceItem, ...] = Field(min_length=1, max_length=10)


class ReviewVerdict(BaseModel):
    """A reviewer's verdict on one decision: written once, never changed."""

    model_config = FROZEN

    verdict_id: UUID
    event_id: UUID
    decision_audit_id: UUID
    consumer_id: Identifier
    verdict: Verdict
    reviewer: Identifier
    #: Masked free text (``mask()`` is applied before it gets here).
    notes: str | None = Field(default=None, max_length=1000)
    #: The agent opinion the reviewer saw, if any, and what it recommended.
    opinion_proposal_id: UUID | None = None
    agent_recommendation: Verdict | None = None
    decided_at: datetime
    #: Recorded after the case's deadline (ADR-0034, decision D): still a label, but the
    #: held Pix was already denied. Older verdicts had no deadline.
    late: bool = False

    @model_validator(mode="after")
    def _consistent(self) -> "ReviewVerdict":
        if (self.opinion_proposal_id is None) != (self.agent_recommendation is None):
            msg = "an agent recommendation needs the opinion it came from, and vice versa"
            raise ValueError(msg)
        for field in ("reviewer", "notes"):
            value = getattr(self, field)
            if value and find_pii(value):
                msg = f"{field} contains personal data: mask it before recording"
                raise ValueError(msg)
        return self

    @property
    def agreed_with_agent(self) -> bool | None:
        if self.agent_recommendation is None:
            return None
        return self.agent_recommendation is self.verdict
