"""Deadline of a Pix held for manual review (ADR-0034, step 1)."""

import dataclasses
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from pydantic import ValidationError

from orchestrator.bootstrap import Runtime, build_runtime
from orchestrator.config import Settings
from orchestrator.domain.decision import Decision
from orchestrator.domain.enums import AssuranceLevel, Outcome, UseCase
from orchestrator.domain.pix_review import PixReviewDeadline, needs_deadline, review_deadline
from tests.unit.application.test_pix_limit import _decide, _payload, _pix, _runtime

RULE = PixReviewDeadline()
#: Brasília is UTC-3 (no daylight saving since 2019).
DAY = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)  # 06:00 in Brasília: the day starts
NIGHT = datetime(2026, 12, 15, 23, 0, tzinfo=UTC)  # 20:00 in Brasília: the night starts


# -- domain ---------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("held_at", "minutes"),
    [
        (DAY, 30),
        (DAY - timedelta(seconds=1), 60),  # 05:59:59 in Brasília
        (NIGHT - timedelta(seconds=1), 30),  # 19:59:59
        (NIGHT, 60),
        (datetime(2026, 12, 16, 5, 0, tzinfo=UTC), 60),  # 02:00, after midnight
    ],
)
def test_the_deadline_is_by_day_or_night_in_brasilia(held_at: datetime, minutes: int) -> None:
    assert review_deadline(RULE, held_at) == held_at + timedelta(minutes=minutes)


def test_rule_bounds() -> None:
    with pytest.raises(ValidationError):
        PixReviewDeadline(day_starts_at=20, night_starts_at=6)
    with pytest.raises(ValidationError):
        PixReviewDeadline(day_minutes=0)
    custom = PixReviewDeadline(day_minutes=10, night_minutes=15, day_starts_at=8)
    assert review_deadline(custom, DAY) == DAY + timedelta(minutes=15)  # 06:00 is night here


def _decision(outcome: Outcome) -> Decision:
    return Decision(
        event_id=_pix("1.00").event_id,
        outcome=outcome,
        required_assurance=AssuranceLevel.NONE,
        selected_factor=None,
        policy_version="policy-v4",
        reason_codes=(),
    )


def test_only_a_pix_held_for_review_has_a_deadline() -> None:
    assert needs_deadline(UseCase.PIX, _decision(Outcome.MANUAL_REVIEW))
    assert not needs_deadline(UseCase.PIX, _decision(Outcome.DENY))
    assert not needs_deadline(UseCase.CREDIT_REQUEST, _decision(Outcome.MANUAL_REVIEW))


# -- decision -------------------------------------------------------------------------------
def _at(runtime: Runtime, now: datetime) -> Runtime:
    decisions = dataclasses.replace(runtime.decisions, clock=lambda: now)
    return dataclasses.replace(runtime, decisions=decisions)


async def _held(runtime: Runtime) -> tuple[dict[str, Any], Any]:
    await _decide(runtime, _pix("2000.00"))
    over = _pix("1500.00")
    return await _decide(runtime, over), over


@pytest.mark.parametrize(("now", "minutes"), [(DAY, 30), (NIGHT, 60)])
async def test_a_held_pix_carries_its_deadline(now: datetime, minutes: int) -> None:
    runtime = _at(_runtime(), now)
    held, event = await _held(runtime)
    assert held["outcome"] == "manual_review"
    due = (now + timedelta(minutes=minutes)).isoformat()
    assert held["review_deadline"] == due
    assert (await _payload(runtime, event))["review_deadline"] == due


async def test_a_pix_that_is_not_held_has_no_deadline() -> None:
    runtime = _at(_runtime(), DAY)
    first = await _decide(runtime, _pix("2000.00"))
    assert first["outcome"] == "step_up"
    assert first["review_deadline"] is None


async def test_without_a_deadline_rule_none_is_set() -> None:
    runtime = _runtime()
    decisions = dataclasses.replace(runtime.decisions, pix_review_deadline=None)
    held, _ = await _held(dataclasses.replace(runtime, decisions=decisions))
    assert held["outcome"] == "manual_review"
    assert held["review_deadline"] is None


def test_settings_configure_the_deadline() -> None:
    settings = Settings(pix_review_deadline_day_minutes=20, pix_review_deadline_night_minutes=45)
    rule = build_runtime(settings).decisions.pix_review_deadline
    assert rule == PixReviewDeadline(day_minutes=20, night_minutes=45)
    assert _runtime().decisions.pix_review_deadline == RULE  # defaults: 30 and 60 minutes
