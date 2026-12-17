"""Findings and hypotheses of the pattern investigator (Phase 3 step 11, ADR-0035). Pure.

A **finding** is produced by a deterministic detector over the lake (no LLM, no label): a
group of entities that behave like a known abuse pattern, with aggregate metrics and a few
examples. A **hypothesis** is the model's reading of one or more findings; it must cite
them (``check_answer``), so a hypothesis without evidence is rejected.
"""

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, JsonValue, model_validator

from orchestrator.domain.primitives import FROZEN

#: Detectors, in the order findings are numbered.
SHARED_DEVICE = "shared_device"
SHARED_NETWORK = "shared_network"
PIX_BURST = "pix_burst"
NEW_ACCOUNT_PIX = "new_account_pix"
SIGNAL_SPIKE = "signal_spike"
DETECTORS = (SHARED_DEVICE, SHARED_NETWORK, PIX_BURST, NEW_ACCOUNT_PIX, SIGNAL_SPIKE)

MAX_HYPOTHESES = 5


class PatternThresholds(BaseModel):
    """When a group becomes a finding. Defaults measured on ``synthetic-lake-v6``."""

    model_config = FROZEN

    #: Distinct customers on one device / one network in the window.
    device_subjects: int = Field(default=5, ge=2)
    network_subjects: int = Field(default=5, ge=2)
    #: Pix from one customer within ``burst_minutes``.
    burst_pix: int = Field(default=5, ge=2)
    burst_minutes: int = Field(default=60, ge=1, le=1440)
    #: Accounts younger than ``new_account_days`` moving at least ``new_account_pix_brl``.
    new_account_days: int = Field(default=30, ge=1)
    new_account_pix_brl: Decimal = Field(default=Decimal("5000.00"), gt=0)
    #: A day whose count of a risk signal is this many standard deviations above the mean,
    #: with at least ``spike_min_events`` events.
    spike_sigma: float = Field(default=2.5, gt=0)
    spike_min_events: int = Field(default=10, ge=1)
    #: Entities listed per finding (the metrics cover all of them).
    examples: int = Field(default=5, ge=1, le=20)


class Finding(BaseModel):
    model_config = FROZEN

    finding_id: str = Field(pattern=r"^F[0-9]+$")
    detector: str
    #: Deterministic one-line description, in Portuguese.
    title: str
    #: Entities in the group (devices, networks, customers or days).
    entities: int = Field(ge=1)
    events: int = Field(ge=0)
    metrics: dict[str, JsonValue]
    #: Up to ``PatternThresholds.examples`` entities, largest first, with their numbers.
    examples: tuple[dict[str, JsonValue], ...]


class Hypothesis(BaseModel):
    model_config = FROZEN

    title: str = Field(min_length=1, max_length=160)
    finding_ids: list[str] = Field(min_length=1)
    explanation: str = Field(min_length=1, max_length=1500)
    suggested_action: str = Field(min_length=1, max_length=600)
    confidence: Literal["low", "medium", "high"]


class PatternAnswer(BaseModel):
    """What the model must answer: a short summary and its hypotheses."""

    model_config = FROZEN

    summary: str = Field(min_length=1, max_length=1500)
    hypotheses: list[Hypothesis] = Field(min_length=1, max_length=MAX_HYPOTHESES)

    @model_validator(mode="after")
    def _distinct(self) -> "PatternAnswer":
        titles = [h.title.casefold() for h in self.hypotheses]
        if len(set(titles)) != len(titles):
            msg = "hypotheses must have distinct titles"
            raise ValueError(msg)
        return self


def check_answer(answer: PatternAnswer, findings: list[Finding]) -> list[str]:
    """Violations of the evidence rule (empty: the answer stands).

    Every cited finding must exist, and every finding must be read by some hypothesis (the
    model may group several, or call one benign, but not ignore it).
    """
    known = {f.finding_id for f in findings}
    violations = []
    cited: set[str] = set()
    for number, hypothesis in enumerate(answer.hypotheses, start=1):
        unknown = sorted(set(hypothesis.finding_ids) - known)
        if unknown:
            violations.append(f"hypothesis {number} cites unknown findings: {', '.join(unknown)}")
        cited |= set(hypothesis.finding_ids)
    ignored = sorted(known - cited, key=lambda f: int(f[1:]))
    if ignored:
        violations.append(f"findings not covered by any hypothesis: {', '.join(ignored)}")
    return violations
