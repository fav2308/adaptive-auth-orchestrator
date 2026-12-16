"""Deterministic provider simulators (ADR-0004).

Every outcome is derived from a hash of ``(seed, provider, key)`` instead of a shared random
generator, so a given input always produces the same result, whatever the call order.
"""

import asyncio
import hashlib
from collections.abc import Mapping
from dataclasses import dataclass, field

from orchestrator.domain.signals import BureauSignals, DeviceSignals, KycStatus
from orchestrator.domain.sim_check import SimSignal
from orchestrator.ports.providers import ProviderError


def stable_unit(*parts: object) -> float:
    """Map the parts to a reproducible float in [0, 1)."""
    digest = hashlib.sha256(":".join(str(p) for p in parts).encode()).digest()
    return int.from_bytes(digest[:8], "big") / 2**64


@dataclass(frozen=True)
class SimulatorConfig:
    latency_ms: int = 0
    failure_rate: float = 0.0
    seed: int = 0

    def __post_init__(self) -> None:
        if self.latency_ms < 0:
            msg = "latency_ms must be >= 0"
            raise ValueError(msg)
        if not 0.0 <= self.failure_rate <= 1.0:
            msg = "failure_rate must be in [0, 1]"
            raise ValueError(msg)


async def simulate_call(
    config: SimulatorConfig, provider: str, key: str, failing_keys: frozenset[str]
) -> None:
    if config.latency_ms:
        await asyncio.sleep(config.latency_ms / 1000)
    if key in failing_keys:
        msg = f"{provider}: simulated outage for a pinned key"
        raise ProviderError(msg)
    if stable_unit(config.seed, provider, "failure", key) < config.failure_rate:
        msg = f"{provider}: simulated failure for key"
        raise ProviderError(msg)


@dataclass(frozen=True)
class DeviceFingerprintSimulator:
    """Incognia-like device fingerprint simulator. ``overrides`` pin specific devices."""

    config: SimulatorConfig = SimulatorConfig()
    overrides: Mapping[str, DeviceSignals] = field(default_factory=dict)
    #: Devices for which the provider always fails (demo of fail-safe behavior).
    failing_keys: frozenset[str] = frozenset()
    name: str = "device-sim"
    billable_item: str = "device_lookup"

    async def lookup(self, device_id: str) -> DeviceSignals:
        await simulate_call(self.config, self.name, device_id, self.failing_keys)
        if device_id in self.overrides:
            return self.overrides[device_id]
        u = stable_unit(self.config.seed, self.name, "profile", device_id)
        return DeviceSignals(
            device_id=device_id,
            trust_score=round(0.6 + 0.4 * u, 4),
            device_age_days=30 + int(970 * u),
        )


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
        await simulate_call(self.config, self.name, subject_id, self.failing_keys)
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
    #: Subjects for which the carrier never answers (demo of the fail-safe).
    failing_keys: frozenset[str] = frozenset()
    name: str = "sim-swap-sim"
    billable_item: str = "sim_swap_check"

    async def last_change(self, subject_id: str) -> SimSignal:
        await simulate_call(self.config, self.name, subject_id, self.failing_keys)
        if subject_id in self.overrides:
            return self.overrides[subject_id]
        u = stable_unit(self.config.seed, self.name, "profile", subject_id)
        if u < SIM_RECENT_CHANGE_RATE:
            return SimSignal(days_since_change=int(u / SIM_RECENT_CHANGE_RATE * 30))
        return SimSignal()
