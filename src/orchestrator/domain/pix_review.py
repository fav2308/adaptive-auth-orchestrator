"""Deadline of a Pix held for manual review (ADR-0034, decision A).

A Pix is instant: a held one cannot wait in the review queue without end. Product-owner
decision: follow the window the Central Bank allows a payer's institution for fraud analysis
of a Pix, 30 minutes by day (06:00 to 20:00, Brasília) and 60 minutes at night (to be
confirmed by legal and compliance). The deadline is platform configuration, not a policy
threshold: it holds whatever policy is active.

Only a Pix sent to manual review gets one. Today that only happens through the new-account
Pix limit (ADR-0028): the Pix policy bands and fail-safe deny, never review. Pure.
"""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, model_validator

from orchestrator.domain.decision import Decision
from orchestrator.domain.enums import Outcome, UseCase
from orchestrator.domain.primitives import FROZEN

BRASILIA = ZoneInfo("America/Sao_Paulo")


class PixReviewDeadline(BaseModel):
    """How long a held Pix may wait for a verdict, by day and at night (Brasília time)."""

    model_config = FROZEN

    day_minutes: int = Field(default=30, ge=1, le=24 * 60)
    night_minutes: int = Field(default=60, ge=1, le=24 * 60)
    #: The day runs from ``day_starts_at`` (inclusive) to ``night_starts_at`` (exclusive).
    day_starts_at: int = Field(default=6, ge=0, le=23)
    night_starts_at: int = Field(default=20, ge=1, le=24)

    @model_validator(mode="after")
    def _day_before_night(self) -> "PixReviewDeadline":
        if self.day_starts_at >= self.night_starts_at:
            msg = "the day must start before the night"
            raise ValueError(msg)
        return self


def needs_deadline(use_case: UseCase, decision: Decision) -> bool:
    """A Pix held for manual review."""
    return use_case is UseCase.PIX and decision.outcome is Outcome.MANUAL_REVIEW


def review_deadline(rule: PixReviewDeadline, held_at: datetime) -> datetime:
    """When the verdict is due: by day or night as the Pix was held, in Brasília time."""
    hour = held_at.astimezone(BRASILIA).hour
    day = rule.day_starts_at <= hour < rule.night_starts_at
    return held_at + timedelta(minutes=rule.day_minutes if day else rule.night_minutes)
