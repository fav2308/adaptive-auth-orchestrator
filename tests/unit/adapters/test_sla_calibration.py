"""Simulators calibrated on the SLA catalog (ADR-0030, step 4)."""

from typing import Any
from uuid import uuid4

import pytest

from orchestrator.adapters import factor_simulators, simulators
from orchestrator.adapters.factor_simulators import (
    BiometricsSimulator,
    FaceBureauSimulator,
    OtpSimulator,
)
from orchestrator.adapters.simulators import (
    BureauSimulator,
    DeviceFingerprintSimulator,
    LatencyProfile,
    SimSwapSimulator,
    SimulatorConfig,
    calibrated_profiles,
)
from orchestrator.adapters.sla_catalog_file import shipped_sla_catalogs
from orchestrator.application.load_check import percentile
from orchestrator.bootstrap import simulator_config
from orchestrator.config import Settings
from orchestrator.domain.enums import FactorType
from orchestrator.domain.sla import SlaService

CATALOG = shipped_sla_catalogs()[-1]


def test_a_profile_keeps_the_contract_with_a_margin() -> None:
    sla = CATALOG.for_service(SlaService.BUREAU_CHECK)  # p95 80, p99 120
    profile = LatencyProfile.from_sla(sla)
    assert profile.at(0.95) == pytest.approx(72)
    assert profile.at(0.99) == pytest.approx(108)
    assert profile.at(0.5) == pytest.approx(36)
    assert profile.at(0.0) == pytest.approx(14.4)
    assert profile.at(1.0) == pytest.approx(114)
    assert profile.at(1.0) < sla.p99_ms  # a healthy call never reaches the p99 timeout


def test_sampled_latencies_follow_the_profile() -> None:
    config = SimulatorConfig(profiles=calibrated_profiles(CATALOG), seed=7)
    samples = sorted(
        config.latency_for("device-sim", "device_lookup", f"dev-{n}") for n in range(20_000)
    )
    assert percentile(samples, 0.95) == pytest.approx(45, rel=0.03)  # 0.9 x p95 50
    assert percentile(samples, 0.99) == pytest.approx(90, rel=0.03)  # 0.9 x p99 100
    assert samples[-1] < 100
    slow = SimulatorConfig(profiles=config.profiles, seed=7, latency_scale=2.0)
    assert slow.latency_for("device-sim", "device_lookup", "dev-1") == pytest.approx(
        2 * config.latency_for("device-sim", "device_lookup", "dev-1")
    )
    # Deterministic per key; a service without a profile keeps the fixed latency.
    assert config.latency_for("device-sim", "device_lookup", "dev-1") == config.latency_for(
        "device-sim", "device_lookup", "dev-1"
    )
    assert SimulatorConfig(latency_ms=20).latency_for("x", "device_lookup", "k") == 20
    assert config.latency_for("orchestrator", None, "k") == 0


def test_invalid_profiles_and_scales() -> None:
    with pytest.raises(ValueError, match="non-decreasing"):
        LatencyProfile(min_ms=1, p50_ms=5, p95_ms=4, p99_ms=6, max_ms=7)
    with pytest.raises(ValueError, match="non-decreasing"):
        LatencyProfile(min_ms=-1, p50_ms=5, p95_ms=6, p99_ms=7, max_ms=8)
    with pytest.raises(ValueError, match="latency_scale"):
        SimulatorConfig(latency_scale=0)
    with pytest.raises(ValueError, match="sim_latency_scale"):
        Settings(sim_latency_scale=0)


def test_the_runtime_calibrates_only_when_asked() -> None:
    assert simulator_config(Settings()).profiles == {}
    calibrated = simulator_config(Settings(sim_latency_profile="sla", sim_latency_scale=1.5))
    assert set(calibrated.profiles) == {s.value for s in SlaService}
    assert calibrated.latency_scale == 1.5


async def test_each_call_samples_its_own_service(monkeypatch: pytest.MonkeyPatch) -> None:
    services: list[Any] = []

    async def record(config: Any, provider: str, key: str, failing: Any, service: Any) -> None:
        services.append((provider, str(service)))

    monkeypatch.setattr(simulators, "simulate_call", record)
    monkeypatch.setattr(factor_simulators, "simulate_call", record)
    await DeviceFingerprintSimulator().lookup("dev-1")
    await BureauSimulator().check("subj-1")
    await SimSwapSimulator().last_change("subj-1")
    face = BiometricsSimulator()
    await face.enrollment("subj-1")
    await face.verify("subj-1", "cap-1")
    await FaceBureauSimulator().match("subj-1", "cap-1")
    otp = OtpSimulator()
    await otp.send(FactorType.OTP_WHATSAPP, uuid4(), "subj-1", 1)
    await otp.verify("otp-x", "123456")
    assert services == [
        ("device-sim", "device_lookup"),
        ("bureau-sim", "bureau_check"),
        ("sim-swap-sim", "sim_swap_check"),
        ("biometrics-sim", "face_enrollment"),
        ("biometrics-sim", "face_biometrics"),
        ("face-bureau-sim", "face_bureau_match"),
        ("otp-sim", "otp_whatsapp"),
        ("otp-sim", "otp_sms"),  # the verify API follows the slower channel's contract
    ]
