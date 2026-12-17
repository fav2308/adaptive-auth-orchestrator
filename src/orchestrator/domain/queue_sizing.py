"""Analysts needed for a review queue with a deadline (ADR-0034, step 3). Pure.

Erlang C (M/M/n): cases arrive at random at ``arrivals_per_hour``, each takes an analyst
``handle_minutes`` on average, and the queue is first come, first served. A case meets its
deadline when it waits at most ``deadline - handle`` minutes. The analysts needed is the
smallest number that meets the deadline for at least ``service_level`` of the cases.

A planning estimate, not a rule: real handling times are not exponential, and arrivals
cluster (a mule account sends several Pix in minutes), which a steady-state formula cannot
see. ``replay_queue`` checks a staffing level against the real arrival times instead. Both
read the lake's arrivals; they decide nothing.
"""

import heapq
import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

#: Above this many analysts the answer is not a staffing plan: stop searching.
MAX_ANALYSTS = 500


def erlang_c(arrivals_per_hour: float, handle_minutes: float, analysts: int) -> float:
    """Probability that a case waits (all ``analysts`` busy); 1.0 when overloaded."""
    load = arrivals_per_hour * handle_minutes / 60  # offered load, in Erlangs
    if analysts <= load:
        return 1.0
    # Erlang B by its recurrence (stable for large n), then C from B.
    blocking = 1.0
    for n in range(1, analysts + 1):
        blocking = load * blocking / (n + load * blocking)
    utilization = load / analysts
    return blocking / (1 - utilization + utilization * blocking)


def on_time_rate(
    arrivals_per_hour: float, handle_minutes: float, analysts: int, deadline_minutes: float
) -> float:
    """Share of cases that start in time to be finished by the deadline."""
    if arrivals_per_hour <= 0:
        return 1.0
    max_wait = deadline_minutes - handle_minutes
    if max_wait < 0:
        return 0.0
    load = arrivals_per_hour * handle_minutes / 60
    waits = erlang_c(arrivals_per_hour, handle_minutes, analysts)
    if waits >= 1.0:
        return 0.0
    return 1 - waits * math.exp(-(analysts - load) * max_wait / handle_minutes)


def analysts_needed(
    arrivals_per_hour: float,
    handle_minutes: float,
    deadline_minutes: float,
    service_level: float,
) -> int:
    """Smallest number of analysts that meets the deadline for ``service_level`` of cases.

    No arrivals: 0. Raises ``ValueError`` on bad inputs or when no staffing reaches the
    level (the handling time does not fit in the deadline).
    """
    if handle_minutes <= 0 or deadline_minutes <= 0 or not 0 < service_level < 1:
        msg = "handle and deadline must be positive and the service level in (0, 1)"
        raise ValueError(msg)
    if arrivals_per_hour < 0:
        msg = "arrivals cannot be negative"
        raise ValueError(msg)
    if arrivals_per_hour == 0:
        return 0
    if handle_minutes > deadline_minutes:
        msg = f"a {handle_minutes}-minute case cannot meet a {deadline_minutes}-minute deadline"
        raise ValueError(msg)
    for analysts in range(1, MAX_ANALYSTS + 1):
        if (
            on_time_rate(arrivals_per_hour, handle_minutes, analysts, deadline_minutes)
            >= service_level
        ):
            return analysts
    msg = f"more than {MAX_ANALYSTS} analysts needed"  # pragma: no cover - unrealistic load
    raise ValueError(msg)  # pragma: no cover


@dataclass(frozen=True, slots=True)
class Arrival:
    """A held case: when it arrived and when its verdict is due."""

    at: datetime
    due: datetime


def replay_queue(
    arrivals: Sequence[Arrival], analysts: int, handle_minutes: float
) -> tuple[bool, ...]:
    """Which cases ``analysts`` decide by their deadline, replaying the real arrivals.

    Deterministic: each case takes exactly ``handle_minutes``. A free analyst takes the
    waiting case with the earliest deadline that can still be met (the queue order of
    ADR-0034, decision C) and skips the others: past its deadline a verdict changes nothing.
    Returns one flag per arrival, in the given order.
    """
    if analysts < 1 or handle_minutes <= 0:
        msg = "at least one analyst and a positive handling time"
        raise ValueError(msg)
    handle = timedelta(minutes=handle_minutes)
    order = sorted(range(len(arrivals)), key=lambda i: arrivals[i].at)
    on_time = [False] * len(arrivals)
    if not order:
        return ()
    start = arrivals[order[0]].at
    free = [start] * analysts  # when each analyst is next free
    waiting: list[tuple[datetime, int]] = []
    nxt = 0
    while True:
        now = heapq.heappop(free)
        while nxt < len(order) and arrivals[order[nxt]].at <= now:
            index = order[nxt]
            heapq.heappush(waiting, (arrivals[index].due, index))
            nxt += 1
        while waiting and waiting[0][0] < now + handle:
            heapq.heappop(waiting)  # cannot be met any more: it expires
        if waiting:
            _, index = heapq.heappop(waiting)
            on_time[index] = True
            heapq.heappush(free, now + handle)
        elif nxt < len(order):
            heapq.heappush(free, arrivals[order[nxt]].at)  # idle until the next arrival
        else:
            return tuple(on_time)
