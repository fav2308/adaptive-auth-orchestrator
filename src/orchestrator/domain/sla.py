"""Provider SLAs (ADR-0030): a versioned catalog, the timeouts it implies and the budget check.

Each provider service has a contracted availability, latency (p95, p99), for factors a
minimum success rate, and service credits when the monthly availability falls short.
Timeouts come from the contracted p99 (product-owner answer B-i), and the stages that run one
after the other inside a decision must fit the decision budget (p95 < 300 ms, PRD): the
process refuses to start otherwise.
"""

from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from itertools import pairwise

from pydantic import BaseModel, Field, field_validator, model_validator

from orchestrator.domain.primitives import FROZEN, VersionLabel


class SlaService(StrEnum):
    """Provider services with a contract; the value is the billable item when there is one."""

    DEVICE_LOOKUP = "device_lookup"
    BUREAU_CHECK = "bureau_check"
    SIM_SWAP_CHECK = "sim_swap_check"
    FACE_ENROLLMENT = "face_enrollment"
    OTP_WHATSAPP = "otp_whatsapp"
    OTP_SMS = "otp_sms"
    FACE_BIOMETRICS = "face_biometrics"
    #: Selfie against the face bureau: 1:1 with the document photo, 1:N search (ADR-0031).
    FACE_BUREAU_MATCH = "face_bureau_match"


#: Services that joined after the first catalog: required only in catalogs valid from then on.
SERVICE_SINCE: dict[SlaService, datetime] = {
    SlaService.FACE_BUREAU_MATCH: datetime(2026, 12, 17, tzinfo=UTC),
}


#: Services called after the decision (a challenge), outside its latency budget.
FACTOR_SERVICES = frozenset(
    {SlaService.OTP_WHATSAPP, SlaService.OTP_SMS, SlaService.FACE_BIOMETRICS}
)


class CreditTier(BaseModel):
    """Monthly availability below ``availability_below`` earns ``credit_rate`` of the spend."""

    model_config = FROZEN

    availability_below: Decimal = Field(gt=0, le=1)
    credit_rate: Decimal = Field(gt=0, le=1)


class ProviderSla(BaseModel):
    model_config = FROZEN

    provider: str = Field(min_length=1)
    service: SlaService
    availability: Decimal = Field(gt=0, le=1)
    p95_ms: int = Field(gt=0)
    p99_ms: int = Field(gt=0)
    #: Factors only: share of attempts the provider must complete (delivered OTP, face result).
    min_success_rate: Decimal | None = Field(default=None, gt=0, le=1)
    credits: tuple[CreditTier, ...] = ()

    @field_validator("credits")
    @classmethod
    def _deepest_last(cls, tiers: tuple[CreditTier, ...]) -> tuple[CreditTier, ...]:
        """Sorted from the shallowest shortfall to the deepest; deeper earns more."""
        ordered = tuple(sorted(tiers, key=lambda t: t.availability_below, reverse=True))
        for shallow, deep in pairwise(ordered):
            if shallow.availability_below == deep.availability_below:
                msg = "credit tiers need distinct availability thresholds"
                raise ValueError(msg)
            if deep.credit_rate <= shallow.credit_rate:
                msg = "a deeper availability shortfall must earn a larger credit"
                raise ValueError(msg)
        return ordered

    @model_validator(mode="after")
    def _consistent(self) -> "ProviderSla":
        if self.p95_ms > self.p99_ms:
            msg = f"{self.service}: p95_ms must not exceed p99_ms"
            raise ValueError(msg)
        if self.credits and self.credits[0].availability_below > self.availability:
            msg = f"{self.service}: credits start at or below the contracted availability"
            raise ValueError(msg)
        is_factor = self.service in FACTOR_SERVICES
        if is_factor != (self.min_success_rate is not None):
            msg = f"{self.service}: min_success_rate is required for factors and only for them"
            raise ValueError(msg)
        return self

    def credit_rate(self, availability: Decimal) -> Decimal:
        """Credit owed for a month at ``availability`` (0 when the contract was met)."""
        rate = Decimal(0)
        for tier in self.credits:
            if availability < tier.availability_below:
                rate = tier.credit_rate
        return rate


class SlaCatalog(BaseModel):
    """One version of the provider contracts; immutable once reviewed (like prices)."""

    model_config = FROZEN

    sla_version: VersionLabel
    valid_from: datetime
    providers: tuple[ProviderSla, ...]

    @model_validator(mode="after")
    def _one_contract_per_service(self) -> "SlaCatalog":
        services = [p.service for p in self.providers]
        if len(services) != len(set(services)):
            msg = "one SLA per service"
            raise ValueError(msg)
        required = {
            s for s in SlaService if SERVICE_SINCE.get(s, self.valid_from) <= self.valid_from
        }
        missing = required - set(services)
        if missing:
            msg = f"no SLA for {', '.join(sorted(missing))}"
            raise ValueError(msg)
        return self

    def for_service(self, service: SlaService) -> ProviderSla:
        return next(p for p in self.providers if p.service is service)

    def has_service(self, service: SlaService) -> bool:
        return any(p.service is service for p in self.providers)

    def for_provider(self, provider: str, service: str) -> ProviderSla | None:
        return next(
            (p for p in self.providers if p.provider == provider and p.service.value == service),
            None,
        )


class Timeouts(BaseModel):
    """Per-call timeouts, in ms. From the SLA p99 unless an operator overrides one."""

    model_config = FROZEN

    device_ms: int = Field(gt=0)
    bureau_ms: int = Field(gt=0)
    sim_check_ms: int = Field(gt=0)
    face_enrollment_ms: int = Field(gt=0)
    factor_ms: int = Field(gt=0)
    #: The face bureau runs in a challenge, outside the decision budget (ADR-0031).
    face_bureau_ms: int = Field(gt=0)


def derive_timeouts(catalog: SlaCatalog) -> Timeouts:
    """Each call waits for its provider's contracted p99, no longer (answer B-i)."""
    p99 = {p.service: p.p99_ms for p in catalog.providers}
    factor_ms = max(p99[s] for s in FACTOR_SERVICES)
    return Timeouts(
        device_ms=p99[SlaService.DEVICE_LOOKUP],
        bureau_ms=p99[SlaService.BUREAU_CHECK],
        sim_check_ms=p99[SlaService.SIM_SWAP_CHECK],
        face_enrollment_ms=p99[SlaService.FACE_ENROLLMENT],
        factor_ms=factor_ms,
        # A catalog from before the bureau joined: wait as long as for a factor.
        face_bureau_ms=p99.get(SlaService.FACE_BUREAU_MATCH, factor_ms),
    )


class SlaBudgetError(ValueError):
    """The decision's sequential stages do not fit its latency budget."""


def budget_stages(
    timeouts: Timeouts,
    *,
    feature_ms: int,
    pix_volume_ms: int,
    shadow_ms: int,
    reserve_ms: int,
    baseline_ms: int = 0,
) -> dict[str, int]:
    """Worst case of each stage of a decision, in the order they run.

    Device, bureau, the feature read and the reads of scorer v4 (baseline and Pix count,
    ADR-0052) run in parallel; then the Pix window, the SIM check
    (before an OTP), the face enrollment (before a face, possibly after the SIM check ruled
    the OTP out), the shadow policy, and a reserve for the decision's own computation.
    """
    return {
        "enrichment": max(timeouts.device_ms, timeouts.bureau_ms, feature_ms, baseline_ms),
        "pix_volume": pix_volume_ms,
        "sim_check": timeouts.sim_check_ms,
        "face_enrollment": timeouts.face_enrollment_ms,
        "shadow": shadow_ms,
        "reserve": reserve_ms,
    }


def check_budget(stages: dict[str, int], budget_ms: int) -> None:
    total = sum(stages.values())
    if total > budget_ms:
        detail = " + ".join(f"{name} {ms}" for name, ms in stages.items())
        msg = f"decision stages take up to {total} ms ({detail}), over the {budget_ms} ms budget"
        raise SlaBudgetError(msg)
