from uuid import UUID

import pytest
from pydantic import ValidationError

from orchestrator.adapters.demo_profiles import DEMO_BUREAU_CAPTURES
from orchestrator.adapters.factor_simulators import (
    DEMO_OTP_CODE,
    DEMO_TRANSACTIONAL_PASSWORD,
    BiometricsSimulator,
    FaceBureauSimulator,
    OtpSimulator,
    TransactionalPasswordSimulator,
)
from orchestrator.adapters.simulators import SimulatorConfig
from orchestrator.domain.enums import FactorType
from orchestrator.domain.factor_results import BiometricVerification, FaceBureauMatch, OtpDispatch
from orchestrator.ports.factors import (
    BiometricsProvider,
    FaceBureauProvider,
    OtpProvider,
    TransactionalPasswordVerifier,
)
from orchestrator.ports.providers import ProviderError

CHALLENGE = UUID("00000000-0000-4000-8000-0000000000c1")
ALWAYS_FAIL = SimulatorConfig(failure_rate=1.0)


# --- OTP ----------------------------------------------------------------------------------


async def test_otp_send_is_deterministic_and_distinct_per_resend() -> None:
    sim: OtpProvider = OtpSimulator()
    first = await sim.send(FactorType.OTP_WHATSAPP, CHALLENGE, "subj-1", 1)
    assert first == await sim.send(FactorType.OTP_WHATSAPP, CHALLENGE, "subj-1", 1)
    resend = await sim.send(FactorType.OTP_WHATSAPP, CHALLENGE, "subj-1", 2)
    assert resend.provider_reference != first.provider_reference
    assert first.channel is FactorType.OTP_WHATSAPP
    assert first.provider_reference.startswith("otp-")
    assert "subj-1" not in first.provider_reference
    assert sim.name == "otp-sim"
    assert sim.channels == frozenset({FactorType.OTP_SMS, FactorType.OTP_WHATSAPP})


async def test_otp_verify_accepts_only_the_demo_code() -> None:
    sim = OtpSimulator()
    dispatch = await sim.send(FactorType.OTP_SMS, CHALLENGE, "subj-1", 1)
    assert await sim.verify(dispatch.provider_reference, DEMO_OTP_CODE)
    assert not await sim.verify(dispatch.provider_reference, "000000")
    assert not await sim.verify("unknown-ref", DEMO_OTP_CODE)


async def test_otp_channel_outage_fails_delivery_only_on_that_channel() -> None:
    sim = OtpSimulator(unavailable_channels=frozenset({FactorType.OTP_WHATSAPP}))
    with pytest.raises(ProviderError):
        await sim.send(FactorType.OTP_WHATSAPP, CHALLENGE, "subj-1", 1)
    await sim.send(FactorType.OTP_SMS, CHALLENGE, "subj-1", 2)


async def test_otp_rejects_non_otp_channel() -> None:
    with pytest.raises(ValueError, match="does not deliver"):
        await OtpSimulator().send(FactorType.FACE_BIOMETRICS, CHALLENGE, "subj-1", 1)


async def test_otp_provider_failure_raises() -> None:
    sim = OtpSimulator(config=ALWAYS_FAIL)
    with pytest.raises(ProviderError):
        await sim.send(FactorType.OTP_SMS, CHALLENGE, "subj-1", 1)
    with pytest.raises(ProviderError):
        await sim.verify("otp-x", DEMO_OTP_CODE)


# --- biometrics ---------------------------------------------------------------------------


async def test_biometrics_is_deterministic_and_stores_no_raw_data() -> None:
    sim: BiometricsProvider = BiometricsSimulator()
    result = await sim.verify("subj-1", "capture-1")
    assert result == await sim.verify("subj-1", "capture-1")
    assert set(BiometricVerification.model_fields) == {
        "passed",
        "provider_reference",
        "liveness_score",
    }
    assert result.provider_reference.startswith("bio-")
    assert sim.name == "biometrics-sim"


async def test_biometrics_overrides_and_pass_rate() -> None:
    sim = BiometricsSimulator(overrides={"capture-spoof": False, "capture-ok": True})
    spoof = await sim.verify("subj-1", "capture-spoof")
    ok = await sim.verify("subj-1", "capture-ok")
    assert not spoof.passed
    assert spoof.liveness_score < 0.5
    assert ok.passed
    assert ok.liveness_score >= 0.85
    assert not (await BiometricsSimulator(pass_rate=0.0).verify("s", "c")).passed
    assert (await BiometricsSimulator(pass_rate=1.0).verify("s", "c")).passed


async def test_biometrics_pass_rate_is_roughly_honored() -> None:
    sim = BiometricsSimulator(pass_rate=0.9)
    results = [(await sim.verify("subj", f"cap-{i}")).passed for i in range(400)]
    assert 0.85 <= sum(results) / len(results) <= 0.95


async def test_biometrics_failures() -> None:
    with pytest.raises(ProviderError):
        await BiometricsSimulator(failing_keys=frozenset({"cap"})).verify("s", "cap")
    with pytest.raises(ProviderError):
        await BiometricsSimulator(config=ALWAYS_FAIL).verify("s", "cap")


@pytest.mark.parametrize("rate", [-0.1, 1.1])
def test_biometrics_pass_rate_validation(rate: float) -> None:
    with pytest.raises(ValueError, match="pass_rate"):
        BiometricsSimulator(pass_rate=rate)


# --- transactional password ---------------------------------------------------------------


async def test_password_simulator() -> None:
    sim: TransactionalPasswordVerifier = TransactionalPasswordSimulator()
    assert await sim.verify("subj-1", DEMO_TRANSACTIONAL_PASSWORD)
    assert not await sim.verify("subj-1", "9999")
    assert sim.name == "orchestrator"
    with pytest.raises(ProviderError):
        await TransactionalPasswordSimulator(config=ALWAYS_FAIL).verify("s", "x")


# --- result models ------------------------------------------------------------------------


def test_result_models_validate() -> None:
    with pytest.raises(ValidationError):
        OtpDispatch(channel=FactorType.OTP_SMS, provider_reference="")
    with pytest.raises(ValidationError):
        BiometricVerification(passed=True, provider_reference="bio-1", liveness_score=1.5)


# --- Face bureau (ADR-0031) ---------------------------------------------------------------


async def test_face_bureau_is_deterministic_and_keeps_only_a_reference() -> None:
    bureau: FaceBureauProvider = FaceBureauSimulator()
    assert bureau.billable_item == "face_bureau_match"
    first = await bureau.match("subj-1", "capture-1")
    assert first == await bureau.match("subj-1", "capture-1")
    assert first.provider_reference.startswith("fbu-")
    assert first.other_identities == 0
    assert set(FaceBureauMatch.model_fields) == {
        "matched", "other_identities", "provider_reference"
    }  # fmt: skip
    results = [
        (await FaceBureauSimulator().match(f"subj-{n}", f"cap-{n}")).matched for n in range(400)
    ]
    assert 0.93 < sum(results) / len(results) < 1.0  # match_rate 0.97
    assert not (await FaceBureauSimulator(match_rate=0.0).match("subj-1", "c")).matched


async def test_face_bureau_pinned_answers_and_failures() -> None:
    bureau = FaceBureauSimulator(overrides=DEMO_BUREAU_CAPTURES, failing_keys=frozenset({"down"}))
    mismatch = await bureau.match("subj-1", "capture-demo-bureau-mismatch")
    assert not mismatch.matched
    duplicate = await bureau.match("subj-1", "capture-demo-bureau-duplicate")
    assert duplicate.matched and duplicate.other_identities == 3
    assert duplicate.provider_reference.startswith("fbu-")  # the consultation's own reference
    with pytest.raises(ProviderError):
        await bureau.match("subj-1", "down")
    with pytest.raises(ProviderError):
        await FaceBureauSimulator(config=ALWAYS_FAIL).match("subj-1", "c")
    with pytest.raises(ValueError, match="match_rate"):
        FaceBureauSimulator(match_rate=1.5)
    with pytest.raises(ValidationError):
        FaceBureauMatch(matched=True, other_identities=-1, provider_reference="fbu-x")
