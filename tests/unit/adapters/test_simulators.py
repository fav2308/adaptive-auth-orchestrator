import time

import pytest

from orchestrator.adapters.simulators import (
    BureauSimulator,
    DeviceFingerprintSimulator,
    SimulatorConfig,
    stable_unit,
)
from orchestrator.domain.signals import BureauSignals, DeviceSignals, KycStatus
from orchestrator.ports.providers import BureauProvider, DeviceFingerprintProvider, ProviderError


def test_stable_unit_is_deterministic_and_bounded() -> None:
    assert stable_unit(1, "a") == stable_unit(1, "a")
    assert stable_unit(1, "a") != stable_unit(2, "a")
    assert all(0.0 <= stable_unit(i) < 1.0 for i in range(100))


@pytest.mark.parametrize(
    "kwargs", [{"latency_ms": -1}, {"failure_rate": -0.1}, {"failure_rate": 1.1}]
)
def test_config_validation(kwargs: dict[str, float]) -> None:
    with pytest.raises(ValueError):
        SimulatorConfig(**kwargs)  # type: ignore[arg-type]


async def test_device_simulator_is_deterministic() -> None:
    sim: DeviceFingerprintProvider = DeviceFingerprintSimulator()
    first = await sim.lookup("dev-1")
    assert first == await sim.lookup("dev-1")
    assert 0.6 <= first.trust_score <= 1.0
    assert first.device_id == "dev-1"
    assert sim.name == "device-sim"
    assert sim.billable_item == "device_lookup"


async def test_device_simulator_overrides() -> None:
    pinned = DeviceSignals(
        device_id="dev-emu", trust_score=0.1, is_emulator=True, device_age_days=0
    )
    sim = DeviceFingerprintSimulator(overrides={"dev-emu": pinned})
    assert await sim.lookup("dev-emu") == pinned


async def test_bureau_simulator_defaults_and_overrides() -> None:
    pinned = BureauSignals(kyc_status=KycStatus.REJECTED, fraud_flags=3, account_age_days=1)
    sim: BureauProvider = BureauSimulator(overrides={"subj-bad": pinned})
    default = await sim.check("subj-1")
    assert default.kyc_status is KycStatus.VERIFIED
    assert default == await sim.check("subj-1")
    assert await sim.check("subj-bad") == pinned
    assert sim.billable_item == "bureau_check"


async def test_failure_rate_one_always_fails() -> None:
    sim = BureauSimulator(config=SimulatorConfig(failure_rate=1.0))
    with pytest.raises(ProviderError):
        await sim.check("subj-1")


async def test_failure_rate_is_roughly_respected_and_reproducible() -> None:
    sim = DeviceFingerprintSimulator(config=SimulatorConfig(failure_rate=0.3, seed=7))

    async def failures() -> int:
        count = 0
        for i in range(500):
            try:
                await sim.lookup(f"dev-{i}")
            except ProviderError:
                count += 1
        return count

    first = await failures()
    assert first == await failures()
    assert 100 < first < 200


async def test_latency_is_simulated() -> None:
    sim = DeviceFingerprintSimulator(config=SimulatorConfig(latency_ms=30))
    start = time.perf_counter()
    await sim.lookup("dev-1")
    assert time.perf_counter() - start >= 0.025
