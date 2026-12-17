"""Ports for authentication factor providers (FR-6, FR-7).

The orchestrator never handles raw secrets beyond passing them to the verifier:
- OTP: the provider generates, delivers and verifies the code (Verify-style API); the
  destination is resolved by the provider from the pseudonymous ``subject_id``.
- Biometrics: the app uploads the capture directly to the provider and sends us only an
  opaque ``capture_reference``; we keep the result and the provider reference (LGPD).
- Transactional password: checked by a verifier; the secret is never stored or logged.

Every method raises ``ProviderError`` when the provider fails (not when the user is wrong).
"""

from datetime import datetime
from typing import Protocol
from uuid import UUID

from orchestrator.domain.enums import FactorType
from orchestrator.domain.factor_results import (
    BiometricVerification,
    FaceBureauMatch,
    FaceEnrollment,
    OtpDispatch,
)


class OtpProvider(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def channels(self) -> frozenset[FactorType]:
        """OTP factors this provider can deliver (e.g. SMS, WhatsApp)."""
        ...

    async def send(
        self, channel: FactorType, challenge_id: UUID, subject_id: str, seq: int
    ) -> OtpDispatch:
        """Deliver a new code. ``seq`` distinguishes resends of the same challenge."""
        ...

    async def verify(self, provider_reference: str, code: str) -> bool:
        """Return whether ``code`` matches the message identified by the reference."""
        ...


class BiometricsProvider(Protocol):
    @property
    def name(self) -> str: ...

    async def verify(self, subject_id: str, capture_reference: str) -> BiometricVerification:
        """Match the capture already uploaded by the app against the subject's enrollment."""
        ...


class FaceBureauProvider(Protocol):
    """Face bureau (ADR-0031): 1:1 against the identity document photo, plus a 1:N search."""

    @property
    def name(self) -> str: ...

    @property
    def billable_item(self) -> str: ...

    async def match(self, subject_id: str, capture_reference: str) -> FaceBureauMatch:
        """Check the capture already uploaded by the app, or raise ``ProviderError``."""
        ...


class FaceEnroller(Protocol):
    """Enrolls a face at the biometrics provider (ADR-0031): the capture the app already
    uploaded becomes the subject's face for later 1:1 matches. Idempotent per subject."""

    @property
    def name(self) -> str: ...

    async def enroll(
        self, subject_id: str, capture_reference: str, *, bureau_checked_at: datetime
    ) -> FaceEnrollment:
        """Enroll the capture as checked against the bureau, or raise ``ProviderError``."""
        ...


class TransactionalPasswordVerifier(Protocol):
    @property
    def name(self) -> str: ...

    async def verify(self, subject_id: str, secret: str) -> bool:
        """Return whether ``secret`` is the subject's transactional password."""
        ...
