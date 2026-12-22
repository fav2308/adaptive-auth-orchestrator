"""Deterministic provider simulators (ADR-0004).

Every outcome is derived from a hash of ``(seed, provider, key)`` instead of a shared random
generator, so a given input always produces the same result, whatever the call order.
"""

import asyncio
import hashlib
from collections.abc import Mapping
from dataclasses import dataclass, field
from itertools import pairwise

from orchestrator.domain.demo_directives import DemoDirective, steer_device, steer_sim
from orchestrator.domain.signals import BureauSignals, DeviceSignals, KycStatus
from orchestrator.domain.sim_check import SimSignal
from orchestrator.domain.sla import ProviderSla, SlaCatalog, SlaService
from orchestrator.ports.providers import ProviderError


def stable_unit(*parts: object) -> float:
    """Map the parts to a reproducible float in [0, 1)."""
    digest = hashlib.sha256(":".join(str(p) for p in parts).encode()).digest()
    return int.from_bytes(digest[:8], "big") / 2**64


#: A healthy simulated provider answers within this share of its contracted p95 and p99.
SLA_HEADROOM = 0.9


@dataclass(frozen=True)
class LatencyProfile:
    """Latency distribution of a simulated service (ADR-0030, step 4).

    Piecewise linear quantile function through (0, min), (0.5, p50), (0.95, p95), (0.99, p99)
    and (1, max): a uniform draw ``u`` maps to a latency, so the simulated p95 and p99 are the
    profile's by construction.
    """

    min_ms: float
    p50_ms: float
    p95_ms: float
    p99_ms: float
    max_ms: float

    def __post_init__(self) -> None:
        points = (self.min_ms, self.p50_ms, self.p95_ms, self.p99_ms, self.max_ms)
        if self.min_ms < 0 or any(a > b for a, b in pairwise(points)):
            msg = "latency quantiles must be >= 0 and non-decreasing"
            raise ValueError(msg)

    @classmethod
    def from_sla(cls, sla: ProviderSla, headroom: float = SLA_HEADROOM) -> "LatencyProfile":
        """A provider that keeps its contract with a margin: p95 and p99 at ``headroom``.

        The slowest call stays under the p99 timeout, so a healthy simulator never times out.
        """
        p95, p99 = sla.p95_ms * headroom, sla.p99_ms * headroom
        return cls(
            min_ms=p95 * 0.2,
            p50_ms=p95 * 0.5,
            p95_ms=p95,
            p99_ms=p99,
            max_ms=p99 + (sla.p99_ms - p99) / 2,
        )

    def at(self, u: float) -> float:
        knots = ((0.0, self.min_ms), (0.5, self.p50_ms), (0.95, self.p95_ms), (0.99, self.p99_ms))
        segments = list(pairwise((*knots, (1.0, self.max_ms))))
        (q0, v0), (q1, v1) = next((seg for seg in segments if u <= seg[1][0]), segments[-1])
        return v0 + (v1 - v0) * (u - q0) / (q1 - q0)


def calibrated_profiles(catalog: SlaCatalog) -> dict[str, LatencyProfile]:
    """One profile per contracted service, keyed by the service (``SlaService`` value)."""
    return {sla.service.value: LatencyProfile.from_sla(sla) for sla in catalog.providers}


@dataclass(frozen=True)
class SimulatorConfig:
    """``latency_ms`` is a fixed delay; a service with a profile samples its latency instead."""

    latency_ms: int = 0
    failure_rate: float = 0.0
    seed: int = 0
    #: Per service (``SlaService`` value): calibrated from the SLA catalog (ADR-0030).
    profiles: Mapping[str, LatencyProfile] = field(default_factory=dict)
    #: Multiplies sampled latencies: above 1 simulates a provider slower than its contract.
    latency_scale: float = 1.0

    def __post_init__(self) -> None:
        if self.latency_ms < 0:
            msg = "latency_ms must be >= 0"
            raise ValueError(msg)
        if not 0.0 <= self.failure_rate <= 1.0:
            msg = "failure_rate must be in [0, 1]"
            raise ValueError(msg)
        if self.latency_scale <= 0:
            msg = "latency_scale must be > 0"
            raise ValueError(msg)

    def latency_for(self, provider: str, service: str | None, key: str) -> float:
        """Milliseconds a call waits: sampled per key when the service has a profile."""
        profile = self.profiles.get(service) if service else None
        if profile is None:
            return float(self.latency_ms)
        u = stable_unit(self.seed, provider, "latency", service, key)
        return profile.at(u) * self.latency_scale


async def simulate_call(
    config: SimulatorConfig,
    provider: str,
    key: str,
    failing_keys: frozenset[str],
    service: str | None = None,
) -> None:
    latency_ms = config.latency_for(provider, service, key)
    if latency_ms:
        await asyncio.sleep(latency_ms / 1000)
    if key in failing_keys:
        msg = f"{provider}: simulated outage for a pinned key"
        raise ProviderError(msg)
    if stable_unit(config.seed, provider, "failure", key) < config.failure_rate:
        msg = f"{provider}: simulated failure for key"
        raise ProviderError(msg)


def _by_prefix[V](profiles: Mapping[str, V], key: str) -> V | None:
    """The profile of the longest prefix of ``key``, or ``None``."""
    matches = [prefix for prefix in profiles if key.startswith(prefix)]
    return profiles[max(matches, key=len)] if matches else None


@dataclass(frozen=True)
class DeviceFingerprintSimulator:
    """Incognia-like device fingerprint simulator. ``overrides`` pin specific devices.

    ``prefix_profiles`` pin every device whose id starts with a prefix (the bank app's
    ``bank-dev-`` devices, ADR-0052): the profile is returned with the device's own id, so a
    new install never comes out with a random trust score or age. Exact ``overrides`` win.
    """

    config: SimulatorConfig = SimulatorConfig()
    overrides: Mapping[str, DeviceSignals] = field(default_factory=dict)
    prefix_profiles: Mapping[str, DeviceSignals] = field(default_factory=dict)
    #: Devices for which the provider always fails (demo of fail-safe behavior).
    failing_keys: frozenset[str] = frozenset()
    name: str = "device-sim"
    billable_item: str = "device_lookup"

    async def lookup(self, device_id: str) -> DeviceSignals:
        await simulate_call(
            self.config, self.name, device_id, self.failing_keys, SlaService.DEVICE_LOOKUP
        )
        if device_id in self.overrides:
            return self.overrides[device_id]
        pinned = _by_prefix(self.prefix_profiles, device_id)
        if pinned is not None:
            return pinned.model_copy(update={"device_id": device_id})
        u = stable_unit(self.config.seed, self.name, "profile", device_id)
        return DeviceSignals(
            device_id=device_id,
            trust_score=round(0.6 + 0.4 * u, 4),
            device_age_days=30 + int(970 * u),
        )

    async def lookup_steered(self, device_id: str, directive: DemoDirective) -> DeviceSignals:
        """A demo scenario's directive applied to the answer (ADR-0052 §3): riskier only."""
        return steer_device(await self.lookup(device_id), directive)


@dataclass(frozen=True)
class BureauSimulator:
    """Bureau/KYC simulator. ``overrides`` pin specific pseudonymous subjects."""

    config: SimulatorConfig = SimulatorConfig()
    overrides: Mapping[str, BureauSignals] = field(default_factory=dict)
    #: Subjects for which the provider always fails (demo of fail-safe behavior).
    failing_keys: frozenset[str] = frozenset()
    name: str = "bureau-sim"
    billable_item: str = "bureau_check"

    async def check(self, subject_id: str) -> BureauSignals:
        await simulate_call(
            self.config, self.name, subject_id, self.failing_keys, SlaService.BUREAU_CHECK
        )
        if subject_id in self.overrides:
            return self.overrides[subject_id]
        u = stable_unit(self.config.seed, self.name, "profile", subject_id)
        return BureauSignals(
            kyc_status=KycStatus.VERIFIED,
            fraud_flags=0,
            account_age_days=60 + int(3000 * u),
        )


#: SYNTHETIC share of numbers whose SIM changed recently (new phone, lost chip).
SIM_RECENT_CHANGE_RATE = 0.005


@dataclass(frozen=True)
class SimSwapSimulator:
    """Carrier SIM-check simulator (ADR-0026). ``overrides`` pin specific subjects."""

    config: SimulatorConfig = SimulatorConfig()
    overrides: Mapping[str, SimSignal] = field(default_factory=dict)
    #: Every subject whose id starts with a prefix (the bank app's customers, ADR-0052).
    prefix_profiles: Mapping[str, SimSignal] = field(default_factory=dict)
    #: Subjects for which the carrier never answers (demo of the fail-safe).
    failing_keys: frozenset[str] = frozenset()
    name: str = "sim-swap-sim"
    billable_item: str = "sim_swap_check"

    async def last_change(self, subject_id: str) -> SimSignal:
        await simulate_call(
            self.config, self.name, subject_id, self.failing_keys, SlaService.SIM_SWAP_CHECK
        )
        if subject_id in self.overrides:
            return self.overrides[subject_id]
        pinned = _by_prefix(self.prefix_profiles, subject_id)
        if pinned is not None:
            return pinned
        u = stable_unit(self.config.seed, self.name, "profile", subject_id)
        if u < SIM_RECENT_CHANGE_RATE:
            return SimSignal(days_since_change=int(u / SIM_RECENT_CHANGE_RATE * 30))
        return SimSignal()

    async def last_change_steered(self, subject_id: str, directive: DemoDirective) -> SimSignal:
        """A demo scenario's directive applied to the answer (ADR-0052 §3): a SIM change can
        only become more recent."""
        signal = await self.last_change(subject_id)
        # ``steer_sim`` keeps a present answer present: the fallback is never taken.
        return steer_sim(signal, directive) or signal
