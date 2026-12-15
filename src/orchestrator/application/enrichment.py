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
from orchestrator.domain.enums import CostCategory, ProviderStatus
from orchestrator.domain.events import AuthEvent
from orchestrator.domain.signals import ProviderOutcome, Signals
from orchestrator.ports.price_catalog import PriceCatalog
from orchestrator.ports.providers import BureauProvider, DeviceFingerprintProvider, ProviderError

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

    def __post_init__(self) -> None:
        if self.timeout_ms <= 0:
            msg = "timeout_ms must be positive"
            raise ValueError(msg)
        if set(self.confidence_weights) != {"device", "bureau"}:
            msg = "confidence_weights must define exactly 'device' and 'bureau'"
            raise ValueError(msg)
        if abs(sum(self.confidence_weights.values()) - 1.0) > 1e-9:
            msg = "confidence_weights must sum to 1"
            raise ValueError(msg)

    async def enrich(self, event: AuthEvent) -> EnrichmentResult:
        device_call, bureau_call = await asyncio.gather(
            self._call(self.device.name, self.device.lookup(event.device_id)),
            self._call(self.bureau.name, self.bureau.check(event.subject_id)),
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

    async def _call(self, provider: str, call: Awaitable[T]) -> _Call[T]:
        start = time.perf_counter()
        result: T | None = None
        try:
            result = await asyncio.wait_for(call, timeout=self.timeout_ms / 1000)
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
