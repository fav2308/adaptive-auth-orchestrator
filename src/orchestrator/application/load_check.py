"""Synthetic load check of the decision latency (ADR-0030, step 4).

Fires SYNTHETIC decisions, ``concurrency`` at a time, through a runtime whose simulators
answer with latencies calibrated on the SLA catalog, and measures each decision as its
client sees it: from the call to the answer. The p95 must stay under the decision budget
(PRD: p95 < 300 ms). It tests the code path and the contracts together, not the hardware:
the target machine still needs its own load test.
"""

import asyncio
import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from orchestrator.application.decision_service import DecisionService
from orchestrator.domain.context import ConsumptionContext
from orchestrator.domain.enums import Channel, UseCase
from orchestrator.domain.events import AuthEvent

_FROZEN = ConfigDict(frozen=True, extra="forbid")

#: SYNTHETIC journeys of the shipped consumer registry, one per use case.
_JOURNEYS: tuple[tuple[UseCase, str, str, str, Decimal | None], ...] = (
    (UseCase.LOGIN, "cards-app", "CC-4120", "cards", None),
    (UseCase.PIX, "pix-app", "CC-3300", "payments", Decimal("250.00")),
    (UseCase.LOGIN, "pix-app", "CC-3300", "payments", None),
    (UseCase.CREDIT_REQUEST, "cards-app", "CC-4120", "cards", Decimal("5000.00")),
    (UseCase.PROFILE_CHANGE, "registry-app", "CC-2210", "registry", None),
)


def percentile(ordered: Sequence[float], q: float) -> float:
    """Linear interpolation between the closest ranks (like DuckDB's ``quantile_cont``)."""
    position = (len(ordered) - 1) * q
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


class LoadCheckResult(BaseModel):
    model_config = _FROZEN

    events: int
    concurrency: int
    budget_ms: int
    by_use_case: dict[str, int]
    errors: int
    #: Decisions degraded because a provider did not answer in time (fail-safe, not an error).
    degraded: int
    #: ``*_UNAVAILABLE`` reason codes in the answers: which signals were missing.
    unavailable: dict[str, int]
    p50_ms: float
    p95_ms: float
    p99_ms: float
    max_ms: float
    throughput_per_s: float = Field(ge=0)

    @property
    def passed(self) -> bool:
        return self.errors == 0 and self.p95_ms < self.budget_ms


def synthetic_events(count: int, *, at: datetime | None = None) -> list[AuthEvent]:
    """``count`` distinct SYNTHETIC events cycling through the journeys."""
    now = at or datetime.now(UTC)
    events = []
    for n in range(count):
        use_case, consumer, cost_center, unit, value = _JOURNEYS[n % len(_JOURNEYS)]
        events.append(
            AuthEvent(
                event_id=UUID(int=n + 1, version=4),
                idempotency_key=f"load-{n}",
                context=ConsumptionContext(
                    consumer_id=consumer,
                    cost_center=cost_center,
                    business_unit=unit,
                    use_case=use_case,
                ),
                channel=Channel.APP,
                subject_id=f"subj-load-{n:06d}",
                device_id=f"dev-load-{n:06d}",
                value_brl=value,
                timestamp=now,
            )
        )
    return events


async def run_load_check(
    decisions: DecisionService,
    events: Sequence[AuthEvent],
    *,
    concurrency: int,
    budget_ms: int,
    clock: Callable[[], float] = time.perf_counter,
) -> LoadCheckResult:
    if concurrency < 1:
        msg = "concurrency must be at least 1"
        raise ValueError(msg)
    if not events:
        msg = "no events to send"
        raise ValueError(msg)
    gate = asyncio.Semaphore(concurrency)
    latencies: list[float] = []
    errors = degraded = 0
    unavailable: dict[str, int] = {}

    async def one(event: AuthEvent) -> None:
        nonlocal errors, degraded
        async with gate:
            started = clock()
            try:
                result = await decisions.decide(event)
            except Exception:  # a failed decision is counted, never raised
                errors += 1
                return
            latencies.append((clock() - started) * 1000)
        answer = result.response
        degraded += answer.get("degraded") is True
        codes = answer.get("reason_codes")
        for code in codes if isinstance(codes, list) else ():
            if isinstance(code, str) and code.endswith("_UNAVAILABLE"):
                unavailable[code] = unavailable.get(code, 0) + 1

    started = clock()
    await asyncio.gather(*(one(e) for e in events))
    elapsed = clock() - started
    by_use_case: dict[str, int] = {}
    for event in events:
        key = event.context.use_case.value
        by_use_case[key] = by_use_case.get(key, 0) + 1
    ordered = sorted(latencies) or [0.0]
    return LoadCheckResult(
        events=len(events),
        concurrency=concurrency,
        budget_ms=budget_ms,
        by_use_case=dict(sorted(by_use_case.items())),
        errors=errors,
        degraded=degraded,
        unavailable=dict(sorted(unavailable.items())),
        p50_ms=round(percentile(ordered, 0.50), 1),
        p95_ms=round(percentile(ordered, 0.95), 1),
        p99_ms=round(percentile(ordered, 0.99), 1),
        max_ms=round(ordered[-1], 1),
        throughput_per_s=round(len(events) / elapsed, 1) if elapsed > 0 else 0.0,
    )


def render_markdown(result: LoadCheckResult, *, profile: str, scale: float) -> str:
    verdict = (
        f"**Pass**: p95 {result.p95_ms:.0f} ms < {result.budget_ms} ms"
        if result.passed
        else f"**FAIL**: p95 {result.p95_ms:.0f} ms, budget {result.budget_ms} ms, "
        f"{result.errors} errors"
    )
    mix = ", ".join(f"{k} {v}" for k, v in result.by_use_case.items())
    missing = ", ".join(f"{k} {v}" for k, v in result.unavailable.items()) or "none"
    return "\n".join(
        [
            "# Decision load check (SYNTHETIC)",
            "",
            f"- Simulator latencies: {profile} (scale {scale:g})",
            f"- Events: {result.events} ({mix}), concurrency {result.concurrency}",
            f"- Latency: p50 {result.p50_ms:.0f} ms, p95 {result.p95_ms:.0f} ms, "
            f"p99 {result.p99_ms:.0f} ms, max {result.max_ms:.0f} ms",
            f"- Throughput: {result.throughput_per_s:g} decisions/s; errors: {result.errors}",
            f"- Degraded decisions (a provider over its timeout): {result.degraded}; "
            f"missing signals: {missing}",
            f"- {verdict}",
            "",
        ]
    )
