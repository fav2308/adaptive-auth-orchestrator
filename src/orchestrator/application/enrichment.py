"""Parallel enrichment with per-provider timeout (FR-2) and cost attribution (FR-8).

A failed or slow provider never fails the request: its signal is missing, confidence drops
and the policy engine decides what to do with less information (FR-13).
"""

import asyncio
import time
from collections.abc import Awaitable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from types import MappingProxyType
from typing import TypeVar

from orchestrator.application.clock import Clock, IdFactory, new_id, utc_now
from orchestrator.domain.cost import CostEvent
from orchestrator.domain.demo_directives import DemoDirective
from orchestrator.domain.enums import CostCategory, ProviderStatus
from orchestrator.domain.events import AuthEvent
from orchestrator.domain.factor_results import FaceEnrollment
from orchestrator.domain.signals import DeviceSignals, ProviderOutcome, Signals
from orchestrator.domain.sim_check import SimSignal
from orchestrator.ports.price_catalog import PriceCatalog
from orchestrator.ports.providers import (
    BureauProvider,
    DeviceFingerprintProvider,
    FaceEnrollmentProvider,
    ProviderError,
    SimSwapProvider,
    SteerableDeviceProvider,
    SteerableSimSwapProvider,
)

T = TypeVar("T")

#: Share of confidence each signal contributes when it is available.
DEFAULT_CONFIDENCE_WEIGHTS: Mapping[str, float] = MappingProxyType({"device": 0.6, "bureau": 0.4})

#: Only calls that produced an effective result are billed (product-owner decision).
#: Timeouts and errors are not billed; any provider charge for them shows up as a
#: reconciliation gap against the invoice (docs/product/metrics.md).
BILLABLE_STATUSES: frozenset[ProviderStatus] = frozenset({ProviderStatus.OK})


@dataclass(frozen=True)
class EnrichmentResult:
    signals: Signals
    cost_events: tuple[CostEvent, ...]


@dataclass(frozen=True)
class SimCheckResult:
    """The carrier's answer (``None``: no answer), how the call ended, and its cost."""

    signal: SimSignal | None
    outcome: ProviderOutcome
    cost_events: tuple[CostEvent, ...]


@dataclass(frozen=True)
class FaceEnrollmentResult:
    """The enrollment (``None``: no answer) and how the call ended. Not billed."""

    enrollment: FaceEnrollment | None
    outcome: ProviderOutcome

    @property
    def enrolled(self) -> bool | None:
        return None if self.enrollment is None else self.enrollment.enrolled


@dataclass(frozen=True)
class _Call[R]:
    result: R | None
    outcome: ProviderOutcome


@dataclass
class Enricher:
    device: DeviceFingerprintProvider
    bureau: BureauProvider
    prices: PriceCatalog
    timeout_ms: int
    confidence_weights: Mapping[str, float] = field(default=DEFAULT_CONFIDENCE_WEIGHTS)
    clock: Clock = utc_now
    id_factory: IdFactory = new_id
    #: Carrier SIM check (ADR-0026), called only when a policy asks for it before an OTP.
    sim: SimSwapProvider | None = None
    #: Its own, short timeout: it runs after enrichment, inside the same decision budget.
    sim_timeout_ms: int = 100
    #: Face enrollment lookup before a face challenge on profile change (ADR-0027).
    face: FaceEnrollmentProvider | None = None
    #: Per-provider timeouts from the SLA p99 (ADR-0030); ``None`` falls back to the ones above.
    device_timeout_ms: int | None = None
    bureau_timeout_ms: int | None = None
    face_timeout_ms: int | None = None

    def __post_init__(self) -> None:
        timeouts = (
            self.timeout_ms,
            self.sim_timeout_ms,
            self.device_timeout_ms,
            self.bureau_timeout_ms,
            self.face_timeout_ms,
        )
        if any(t is not None and t <= 0 for t in timeouts):
            msg = "timeout_ms, sim_timeout_ms and the per-provider timeouts must be positive"
            raise ValueError(msg)
        if set(self.confidence_weights) != {"device", "bureau"}:
            msg = "confidence_weights must define exactly 'device' and 'bureau'"
            raise ValueError(msg)
        if abs(sum(self.confidence_weights.values()) - 1.0) > 1e-9:
            msg = "confidence_weights must sum to 1"
            raise ValueError(msg)

    async def enrich(
        self, event: AuthEvent, directive: DemoDirective | None = None
    ) -> EnrichmentResult:
        """Device and bureau in parallel. A demo ``directive`` (ADR-0052 §3), already guarded
        by the caller, reaches only a simulator; a real adapter is called as always."""
        device_call, bureau_call = await asyncio.gather(
            self._call(
                self.device.name, self._device_lookup(event, directive), self.device_timeout_ms
            ),
            self._call(
                self.bureau.name, self.bureau.check(event.subject_id), self.bureau_timeout_ms
            ),
        )
        confidence = 0.0
        if device_call.result is not None:
            confidence += self.confidence_weights["device"]
        if bureau_call.result is not None:
            confidence += self.confidence_weights["bureau"]

        signals = Signals(
            device=device_call.result,
            bureau=bureau_call.result,
            providers=(device_call.outcome, bureau_call.outcome),
            confidence=round(confidence, 6),
        )
        cost_events = tuple(
            self._cost_event(event, item, call.outcome)
            for item, call in (
                (self.device.billable_item, device_call),
                (self.bureau.billable_item, bureau_call),
            )
            if call.outcome.status in BILLABLE_STATUSES
        )
        return EnrichmentResult(signals=signals, cost_events=cost_events)

    def _device_lookup(
        self, event: AuthEvent, directive: DemoDirective | None
    ) -> Awaitable[DeviceSignals]:
        if directive is not None and isinstance(self.device, SteerableDeviceProvider):
            return self.device.lookup_steered(event.device_id, directive)
        return self.device.lookup(event.device_id)

    async def sim_check(
        self, event: AuthEvent, directive: DemoDirective | None = None
    ) -> SimCheckResult:
        """Ask the carrier about the subject's SIM. Never raises: no answer is ``None``.

        A demo ``directive`` reaches only a simulator, like in ``enrich``."""
        if self.sim is None:
            outcome = ProviderOutcome(
                provider="sim-check", status=ProviderStatus.ERROR, latency_ms=0
            )
            return SimCheckResult(signal=None, outcome=outcome, cost_events=())
        sim = self.sim
        lookup: Awaitable[SimSignal] = (
            sim.last_change_steered(event.subject_id, directive)
            if directive is not None and isinstance(sim, SteerableSimSwapProvider)
            else sim.last_change(event.subject_id)
        )
        call = await self._call(sim.name, lookup, self.sim_timeout_ms)
        costs = (
            (self._cost_event(event, self.sim.billable_item, call.outcome),)
            if call.outcome.status in BILLABLE_STATUSES
            else ()
        )
        return SimCheckResult(signal=call.result, outcome=call.outcome, cost_events=costs)

    async def face_enrollment(self, event: AuthEvent) -> FaceEnrollmentResult:
        """Ask whether the subject has a face enrolled. Never raises: no answer is ``None``."""
        if self.face is None:
            outcome = ProviderOutcome(
                provider="face-enrollment", status=ProviderStatus.ERROR, latency_ms=0
            )
            return FaceEnrollmentResult(enrollment=None, outcome=outcome)
        call = await self._call(
            self.face.name,
            self.face.enrollment(event.subject_id),
            self.face_timeout_ms or self.sim_timeout_ms,
        )
        return FaceEnrollmentResult(enrollment=call.result, outcome=call.outcome)

    async def _call(
        self, provider: str, call: Awaitable[T], timeout_ms: int | None = None
    ) -> _Call[T]:
        start = time.perf_counter()
        result: T | None = None
        try:
            result = await asyncio.wait_for(call, timeout=(timeout_ms or self.timeout_ms) / 1000)
            status = ProviderStatus.OK
        except TimeoutError:
            status = ProviderStatus.TIMEOUT
        except ProviderError:
            status = ProviderStatus.ERROR
        latency_ms = int((time.perf_counter() - start) * 1000)
        return _Call(
            result=result,
            outcome=ProviderOutcome(provider=provider, status=status, latency_ms=latency_ms),
        )

    def _cost_event(self, event: AuthEvent, item: str, outcome: ProviderOutcome) -> CostEvent:
        """Attribute the call to the consumer that triggered it, with a frozen price."""
        now = self.clock()
        price = self.prices.price_for(item, outcome.provider, now)
        return CostEvent(
            cost_event_id=self.id_factory(),
            context=event.context,
            category=CostCategory.ENRICHMENT,
            item=item,
            provider=outcome.provider,
            quantity=1,
            unit_cost_brl=price.unit_cost_brl,
            cost_brl=price.unit_cost_brl * Decimal(1),
            price_version=price.price_version,
            triggered_by_event_id=event.event_id,
            timestamp=now,
        )
