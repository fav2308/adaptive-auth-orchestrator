"""Erlang C sizing of a review queue with a deadline (ADR-0034, step 3)."""

from datetime import UTC, datetime, timedelta

import pytest

from orchestrator.domain.queue_sizing import (
    Arrival,
    analysts_needed,
    erlang_c,
    on_time_rate,
    replay_queue,
)


def test_erlang_c_matches_the_textbook() -> None:
    # 3 Erlangs (60 cases/h of 3 min) on 4 agents: P(wait) = 0.5094 (standard tables).
    assert erlang_c(60, 3, 4) == pytest.approx(0.5094, abs=1e-4)
    assert erlang_c(60, 3, 3) == 1.0  # overloaded: every case waits
    assert erlang_c(60, 3, 20) < 1e-6


def test_on_time_rate() -> None:
    assert on_time_rate(0, 10, 0, 30) == 1.0
    assert on_time_rate(6, 10, 1, 30) == 0.0  # 1 Erlang on 1 analyst: overloaded
    assert on_time_rate(6, 40, 5, 30) == 0.0  # the case does not fit in the deadline
    one, two = on_time_rate(3, 10, 1, 30), on_time_rate(3, 10, 2, 30)
    assert 0 < one < two < 1
    # 0.5 Erlang on 1 analyst: 1 - 0.5 * exp(-0.5 * 20 / 10)
    assert one == pytest.approx(1 - 0.5 * 0.36788, abs=1e-4)
    # Handling exactly the deadline: on time only if it starts at once.
    assert on_time_rate(3, 30, 2, 30) == pytest.approx(1 - erlang_c(3, 30, 2))


@pytest.mark.parametrize(
    ("arrivals", "deadline", "expected"),
    [(0, 30, 0), (0.1, 30, 1), (3, 30, 2), (3, 60, 1), (12, 30, 4), (30, 30, 7)],
)
def test_analysts_needed(arrivals: float, deadline: int, expected: int) -> None:
    needed = analysts_needed(arrivals, 10, deadline, 0.95)
    assert needed == expected
    if needed:
        assert on_time_rate(arrivals, 10, needed, deadline) >= 0.95
        assert on_time_rate(arrivals, 10, needed - 1, deadline) < 0.95


@pytest.mark.parametrize(
    ("arrivals", "handle", "deadline", "level"),
    [(1, 0, 30, 0.9), (1, 10, 0, 0.9), (1, 10, 30, 1.0), (1, 10, 30, 0), (-1, 10, 30, 0.9)],
)
def test_bad_inputs(arrivals: float, handle: float, deadline: float, level: float) -> None:
    with pytest.raises(ValueError, match=r"positive|negative"):
        analysts_needed(arrivals, handle, deadline, level)


def test_a_case_longer_than_the_deadline_cannot_be_staffed() -> None:
    with pytest.raises(ValueError, match="cannot meet"):
        analysts_needed(1, 40, 30, 0.9)


T0 = datetime(2026, 12, 15, 3, 0, tzinfo=UTC)


def _arrival(minute: float, deadline: float = 60) -> Arrival:
    at = T0 + timedelta(minutes=minute)
    return Arrival(at, at + timedelta(minutes=deadline))


def test_replay_a_burst() -> None:
    burst = [_arrival(0) for _ in range(9)]  # one account, nine Pix at once
    assert sum(replay_queue(burst, 1, 10)) == 6  # 0, 10, ..., 50 minutes: six fit in 60
    assert sum(replay_queue(burst, 2, 10)) == 9
    assert replay_queue([], 1, 10) == ()


def test_replay_takes_the_earliest_deadline_first() -> None:
    busy = _arrival(0)  # the analyst is busy until minute 10
    late_due = _arrival(1, deadline=60)  # due at 61
    early_due = _arrival(2, deadline=25)  # due at 27: first come, first served would miss it
    hopeless = _arrival(3, deadline=15)  # due at 18: cannot be met from minute 10, skipped
    flags = replay_queue([busy, late_due, early_due, hopeless], 1, 10)
    assert flags == (True, True, True, False)


def test_replay_waits_for_the_next_arrival() -> None:
    spread = [_arrival(0), _arrival(120), _arrival(240)]
    assert replay_queue(spread, 1, 10) == (True, True, True)


@pytest.mark.parametrize(("analysts", "handle"), [(0, 10), (1, 0)])
def test_replay_bad_inputs(analysts: int, handle: float) -> None:
    with pytest.raises(ValueError, match="analyst"):
        replay_queue([_arrival(0)], analysts, handle)
