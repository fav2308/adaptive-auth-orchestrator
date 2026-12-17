"""Deterministic simulators for authentication factor providers (ADR-0004).

SYNTHETIC: the accepted OTP code and transactional password are fixed demo values, documented
in the README. Outcomes come from ``stable_unit`` hashes, so tests and demos are reproducible.
"""

import hashlib
import hmac
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from orchestrator.adapters.simulators import SimulatorConfig, simulate_call, stable_unit
from orchestrator.domain.enums import FactorType
from orchestrator.domain.factor_results import (
    BiometricVerification,
    FaceBureauMatch,
    FaceEnrollment,
    OtpDispatch,
)
from orchestrator.domain.sla import SlaService
from orchestrator.ports.providers import ProviderError

#: SYNTHETIC demo secrets. Never real credentials.
DEMO_OTP_CODE = "123456"
DEMO_TRANSACTIONAL_PASSWORD = "2468"  # noqa: S105 - synthetic demo value

_NO_LATENCY = SimulatorConfig()
_OTP_CHANNELS = frozenset({FactorType.OTP_SMS, FactorType.OTP_WHATSAPP})


def _reference(prefix: str, *parts: object) -> str:
    digest = hashlib.sha256(":".join(str(p) for p in parts).encode()).hexdigest()
    return f"{prefix}-{digest[:24]}"


@dataclass(frozen=True)
class OtpSimulator:
    """Verify-style OTP provider: delivers on SMS/WhatsApp and checks the code itself."""

    config: SimulatorConfig = _NO_LATENCY
    accepted_code: str = DEMO_OTP_CODE
    #: Channels in outage: every send fails (demo of the fallback to another channel).
    unavailable_channels: frozenset[FactorType] = frozenset()
    name: str = "otp-sim"
    channels: frozenset[FactorType] = _OTP_CHANNELS
    #: The verify API is not per channel: its latency follows the slower channel's contract.
    verify_service: str = FactorType.OTP_SMS.value

    async def send(
        self, channel: FactorType, challenge_id: UUID, subject_id: str, seq: int
    ) -> OtpDispatch:
        if channel not in self.channels:
            msg = f"{self.name} does not deliver {channel}"
            raise ValueError(msg)
        key = f"send:{channel}:{challenge_id}:{seq}"
        await simulate_call(self.config, self.name, key, frozenset(), channel.value)
        if channel in self.unavailable_channels:
            msg = f"{self.name}: {channel} is unavailable"
            raise ProviderError(msg)
        reference = _reference("otp", self.config.seed, channel, challenge_id, subject_id, seq)
        return OtpDispatch(channel=channel, provider_reference=reference)

    async def verify(self, provider_reference: str, code: str) -> bool:
        await simulate_call(
            self.config,
            self.name,
            f"verify:{provider_reference}",
            frozenset(),
            self.verify_service,
        )
        if not provider_reference.startswith("otp-"):
            return False
        return hmac.compare_digest(code.encode(), self.accepted_code.encode())


@dataclass(frozen=True)
class BiometricsSimulator:
    """Face match + liveness. ``overrides`` pin the result for specific capture references."""

    config: SimulatorConfig = _NO_LATENCY
    pass_rate: float = 0.9
    overrides: Mapping[str, bool] = field(default_factory=dict)
    #: Capture references for which the provider always fails.
    failing_keys: frozenset[str] = frozenset()
    #: Subjects without an enrolled face (ADR-0027); everyone else is enrolled.
    not_enrolled: frozenset[str] = frozenset()
    #: Subjects whose enrollment onboarding checked against the face bureau, and when
    #: (ADR-0031). Everyone else enrolled before the bureau joined (answer D-i).
    bureau_checked: Mapping[str, datetime] = field(default_factory=dict)
    #: Faces enrolled through a bureau selfie while running (ADR-0031): the provider's own
    #: store, shared by the enrollment lookup and the challenge that enrolls.
    enrolled_by_bureau: dict[str, datetime] = field(default_factory=dict)
    name: str = "biometrics-sim"

    def __post_init__(self) -> None:
        if not 0.0 <= self.pass_rate <= 1.0:
            msg = "pass_rate must be in [0, 1]"
            raise ValueError(msg)

    async def enrollment(self, subject_id: str) -> FaceEnrollment:
        """The subject's enrollment (``failing_keys`` match subject ids too)."""
        await simulate_call(
            self.config, self.name, subject_id, self.failing_keys, SlaService.FACE_ENROLLMENT
        )
        if subject_id in self.enrolled_by_bureau:
            return FaceEnrollment(
                enrolled=True, bureau_checked_at=self.enrolled_by_bureau[subject_id]
            )
        if subject_id in self.not_enrolled:
            return FaceEnrollment(enrolled=False)
        return FaceEnrollment(enrolled=True, bureau_checked_at=self.bureau_checked.get(subject_id))

    async def enroll(
        self, subject_id: str, capture_reference: str, *, bureau_checked_at: datetime
    ) -> FaceEnrollment:
        """Enroll the capture (``failing_keys`` match subject ids too); the first one stays."""
        await simulate_call(
            self.config, self.name, subject_id, self.failing_keys, SlaService.FACE_ENROLLMENT
        )
        checked_at = self.enrolled_by_bureau.setdefault(subject_id, bureau_checked_at)
        return FaceEnrollment(enrolled=True, bureau_checked_at=checked_at)

    async def verify(self, subject_id: str, capture_reference: str) -> BiometricVerification:
        await simulate_call(
            self.config, self.name, capture_reference, self.failing_keys, FactorType.FACE_BIOMETRICS
        )
        u = stable_unit(self.config.seed, self.name, "match", subject_id, capture_reference)
        passed = self.overrides.get(capture_reference, u < self.pass_rate)
        liveness = 0.85 + 0.15 * u if passed else 0.5 * u
        return BiometricVerification(
            passed=passed,
            provider_reference=_reference("bio", self.config.seed, subject_id, capture_reference),
            liveness_score=round(liveness, 4),
        )


@dataclass(frozen=True)
class FaceBureauSimulator:
    """Face bureau (ADR-0031): 1:1 with the document photo and a 1:N search. SYNTHETIC.

    ``overrides`` pin the answer for specific capture references (demos and tests).
    """

    config: SimulatorConfig = _NO_LATENCY
    match_rate: float = 0.97
    overrides: Mapping[str, FaceBureauMatch] = field(default_factory=dict)
    #: Capture references for which the bureau always fails.
    failing_keys: frozenset[str] = frozenset()
    name: str = "face-bureau-sim"
    billable_item: str = SlaService.FACE_BUREAU_MATCH.value

    def __post_init__(self) -> None:
        if not 0.0 <= self.match_rate <= 1.0:
            msg = "match_rate must be in [0, 1]"
            raise ValueError(msg)

    async def match(self, subject_id: str, capture_reference: str) -> FaceBureauMatch:
        await simulate_call(
            self.config,
            self.name,
            capture_reference,
            self.failing_keys,
            SlaService.FACE_BUREAU_MATCH,
        )
        reference = _reference("fbu", self.config.seed, subject_id, capture_reference)
        if capture_reference in self.overrides:
            pinned = self.overrides[capture_reference]
            return pinned.model_copy(update={"provider_reference": reference})
        u = stable_unit(self.config.seed, self.name, "match", subject_id, capture_reference)
        return FaceBureauMatch(
            matched=u < self.match_rate, other_identities=0, provider_reference=reference
        )


@dataclass(frozen=True)
class TransactionalPasswordSimulator:
    """Checks a synthetic transactional password. Free: not billed (item A)."""

    config: SimulatorConfig = _NO_LATENCY
    accepted_secret: str = DEMO_TRANSACTIONAL_PASSWORD
    name: str = "orchestrator"

    async def verify(self, subject_id: str, secret: str) -> bool:
        await simulate_call(self.config, self.name, f"password:{subject_id}", frozenset())
        return hmac.compare_digest(secret.encode(), self.accepted_secret.encode())
