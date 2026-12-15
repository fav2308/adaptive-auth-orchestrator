"""Signals gathered by enrichment (device fingerprint, bureau/KYC)."""

from enum import StrEnum

from pydantic import BaseModel, Field, model_validator

from orchestrator.domain.enums import ProviderStatus
from orchestrator.domain.primitives import FROZEN, Identifier, UnitInterval


class KycStatus(StrEnum):
    VERIFIED = "verified"
    PENDING = "pending"
    REJECTED = "rejected"


class DeviceSignals(BaseModel):
    """Trust attributes returned by a device fingerprint provider."""

    model_config = FROZEN

    device_id: Identifier
    trust_score: UnitInterval
    is_emulator: bool = False
    is_rooted: bool = False
    device_age_days: int = Field(ge=0)
    location_mismatch: bool = False


class BureauSignals(BaseModel):
    """KYC and fraud data returned by a bureau provider. No raw PII."""

    model_config = FROZEN

    kyc_status: KycStatus
    fraud_flags: int = Field(ge=0)
    account_age_days: int = Field(ge=0)


class ProviderOutcome(BaseModel):
    """How one provider call ended, kept for audit and confidence computation."""

    model_config = FROZEN

    provider: Identifier
    status: ProviderStatus
    latency_ms: int = Field(ge=0)


class Signals(BaseModel):
    """Everything enrichment produced for one event.

    A missing signal (``None``) means the provider failed or timed out; that lowers
    ``confidence`` but never availability (FR-2).
    """

    model_config = FROZEN

    device: DeviceSignals | None = None
    bureau: BureauSignals | None = None
    providers: tuple[ProviderOutcome, ...] = ()
    confidence: UnitInterval

    @property
    def degraded(self) -> bool:
        return any(p.status is not ProviderStatus.OK for p in self.providers)

    @model_validator(mode="after")
    def _unique_providers(self) -> "Signals":
        names = [p.provider for p in self.providers]
        if len(names) != len(set(names)):
            msg = "each provider may appear only once in signals"
            raise ValueError(msg)
        return self
