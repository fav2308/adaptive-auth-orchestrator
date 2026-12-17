"""Versioned policy engine with non-overridable security floors (FR-4, FR-11, FR-13).

Evaluation order:
1. The score band of the use case gives a base outcome.
2. High-value transactions raise the minimum assurance.
3. Degraded signals (confidence below the minimum; 0.7 in v1, so any provider outage
   counts) apply the fail-safe matrix. The result is never weaker than the base outcome.
4. The consumer's override, if any, tightens the result (stricter only: higher minimum
   assurance, deny from a lower score).
5. The security floor of the use case is applied last (minimum assurance, hard blocks such
   as a rejected KYC, automatic deny by score). Neither a policy nor a consumer override
   can make the result weaker than the floor.

All thresholds are SYNTHETIC placeholders pending product-owner calibration.
"""

from collections.abc import Mapping
from decimal import Decimal
from types import MappingProxyType

from pydantic import BaseModel, Field, model_validator

from orchestrator.domain.consumer import ConsumerPolicyOverride
from orchestrator.domain.enums import AssuranceLevel, Outcome, UseCase
from orchestrator.domain.events import AuthEvent
from orchestrator.domain.otp_suspension import (
    BureauSelfieRule,
    FaceEnrollmentRule,
    FaceInsteadOfReviewRule,
    OtpSuspensionRule,
)
from orchestrator.domain.pix_limit import NewAccountPixLimit
from orchestrator.domain.primitives import BRL, FROZEN, ReasonCode, UnitInterval, VersionLabel
from orchestrator.domain.risk import MAX_SCORE, RiskAssessment
from orchestrator.domain.sim_check import SimCheckRule

_STRICTNESS: Mapping[Outcome, int] = MappingProxyType(
    {Outcome.ALLOW: 0, Outcome.STEP_UP: 1, Outcome.MANUAL_REVIEW: 2, Outcome.DENY: 3}
)


class OutcomeSpec(BaseModel):
    """An outcome and the assurance it requires (only ``step_up`` requires one)."""

    model_config = FROZEN

    outcome: Outcome
    required_assurance: AssuranceLevel = AssuranceLevel.NONE

    @model_validator(mode="after")
    def _consistent(self) -> "OutcomeSpec":
        needs_level = self.outcome is Outcome.STEP_UP
        has_level = self.required_assurance is not AssuranceLevel.NONE
        if needs_level != has_level:
            msg = "required_assurance must be above NONE for step_up and NONE otherwise"
            raise ValueError(msg)
        return self

    def strictness(self) -> tuple[int, int]:
        return (_STRICTNESS[self.outcome], int(self.required_assurance))

    def require_at_least(self, level: AssuranceLevel) -> "OutcomeSpec":
        """Raise the assurance to ``level``; ``allow`` becomes ``step_up``."""
        if level is AssuranceLevel.NONE or self.outcome in (Outcome.DENY, Outcome.MANUAL_REVIEW):
            return self
        return OutcomeSpec(
            outcome=Outcome.STEP_UP, required_assurance=max(level, self.required_assurance)
        )


ALLOW = OutcomeSpec(outcome=Outcome.ALLOW)
DENY = OutcomeSpec(outcome=Outcome.DENY)
REVIEW = OutcomeSpec(outcome=Outcome.MANUAL_REVIEW)


def step_up(level: AssuranceLevel) -> OutcomeSpec:
    return OutcomeSpec(outcome=Outcome.STEP_UP, required_assurance=level)


def stricter(a: OutcomeSpec, b: OutcomeSpec) -> OutcomeSpec:
    return a if a.strictness() >= b.strictness() else b


class ScoreBand(BaseModel):
    """Scores up to ``max_score`` (inclusive) map to ``spec``."""

    model_config = FROZEN

    max_score: int = Field(ge=0, le=MAX_SCORE)
    spec: OutcomeSpec


class UseCasePolicy(BaseModel):
    model_config = FROZEN

    bands: tuple[ScoreBand, ...] = Field(min_length=1)
    min_confidence: UnitInterval
    on_degraded: OutcomeSpec
    high_value_from_brl: BRL | None = None
    high_value_min_assurance: AssuranceLevel = AssuranceLevel.NONE
    high_value_on_degraded: OutcomeSpec | None = None

    @model_validator(mode="after")
    def _bands_cover_scale(self) -> "UseCasePolicy":
        limits = [b.max_score for b in self.bands]
        if limits != sorted(set(limits)) or limits[-1] != MAX_SCORE:
            msg = f"bands must be strictly ascending and end at {MAX_SCORE}"
            raise ValueError(msg)
        return self

    def band_for(self, score: int) -> OutcomeSpec:
        return next(b.spec for b in self.bands if score <= b.max_score)


class Policy(BaseModel):
    model_config = FROZEN

    version: VersionLabel
    use_cases: Mapping[UseCase, UseCasePolicy]
    #: Check the SIM before an OTP (ADR-0026); ``None``: no check (policy-v1 to v3).
    sim_check: SimCheckRule | None = None
    #: A definitive face failure suspends OTP (ADR-0027); ``None``: never (policy-v1 to v3).
    otp_suspension: OtpSuspensionRule | None = None
    #: Without an enrolled face, go to manual review (ADR-0027); ``None``: no check.
    face_enrollment: FaceEnrollmentRule | None = None
    #: Face instead of a score-band review when the face is bureau-checked (ADR-0031).
    face_instead_of_review: FaceInsteadOfReviewRule | None = None
    #: A bureau selfie instead of review for a customer without a face (ADR-0031).
    bureau_selfie: BureauSelfieRule | None = None
    #: Hold the Pix of new accounts above a rolling limit (ADR-0028); ``None``: no limit.
    new_account_pix_limit: NewAccountPixLimit | None = None

    @model_validator(mode="after")
    def _covers_all_use_cases(self) -> "Policy":
        missing = set(UseCase) - set(self.use_cases)
        if missing:
            msg = f"policy is missing use cases: {sorted(missing)}"
            raise ValueError(msg)
        if self.bureau_selfie is not None:
            checked = (
                self.face_enrollment.manual_review_without_face if self.face_enrollment else ()
            )
            if not set(self.bureau_selfie.use_cases) <= set(checked):
                msg = "bureau_selfie use cases must be checked by face_enrollment"
                raise ValueError(msg)
        return self


class SecurityFloor(BaseModel):
    """Minimum protection per use case. Lives in code, not in any consumer policy (FR-11)."""

    model_config = FROZEN

    min_assurance: AssuranceLevel
    deny_from_score: int | None = Field(default=None, ge=0, le=MAX_SCORE)
    #: Reason codes that block the event whatever the score (e.g. KYC rejected).
    block_on_reasons: frozenset[ReasonCode] = frozenset()
    block_outcome: Outcome = Outcome.DENY

    @model_validator(mode="after")
    def _block_is_blocking(self) -> "SecurityFloor":
        if self.block_outcome not in (Outcome.DENY, Outcome.MANUAL_REVIEW):
            msg = "block_outcome must be deny or manual_review"
            raise ValueError(msg)
        return self


#: Signals that must never be cleared by any factor.
_HARD_BLOCK_REASONS: frozenset[str] = frozenset({"KYC_REJECTED"})


SECURITY_FLOORS: Mapping[UseCase, SecurityFloor] = MappingProxyType(
    {
        UseCase.LOGIN: SecurityFloor(
            min_assurance=AssuranceLevel.NONE, block_on_reasons=_HARD_BLOCK_REASONS
        ),
        UseCase.PIX: SecurityFloor(
            min_assurance=AssuranceLevel.LOW,
            deny_from_score=90,
            block_on_reasons=_HARD_BLOCK_REASONS,
        ),
        UseCase.CREDIT_REQUEST: SecurityFloor(
            min_assurance=AssuranceLevel.LOW,
            block_on_reasons=_HARD_BLOCK_REASONS,
            block_outcome=Outcome.MANUAL_REVIEW,
        ),
        UseCase.PROFILE_CHANGE: SecurityFloor(
            min_assurance=AssuranceLevel.SUBSTANTIAL, block_on_reasons=_HARD_BLOCK_REASONS
        ),
    }
)


class PolicyResult(BaseModel):
    model_config = FROZEN

    outcome: Outcome
    required_assurance: AssuranceLevel
    policy_version: VersionLabel
    reason_codes: tuple[ReasonCode, ...] = ()


def evaluate(
    event: AuthEvent,
    assessment: RiskAssessment,
    policy: Policy,
    floors: Mapping[UseCase, SecurityFloor] = SECURITY_FLOORS,
    override: ConsumerPolicyOverride | None = None,
) -> PolicyResult:
    """Apply the policy to a scored event. Pure and deterministic.

    ``override`` is the consumer's stricter-only override for this use case; it is applied
    after the policy and before the security floor, which always has the last word.
    """
    use_case = event.context.use_case
    rules = policy.use_cases[use_case]
    floor = floors[use_case]
    reasons: list[str] = []

    spec = rules.band_for(assessment.score)

    high_value = (
        rules.high_value_from_brl is not None
        and event.value_brl is not None
        and event.value_brl >= rules.high_value_from_brl
    )
    if high_value:
        reasons.append("HIGH_VALUE_TRANSACTION")
        spec = spec.require_at_least(rules.high_value_min_assurance)

    if assessment.confidence < rules.min_confidence:
        reasons.append("DEGRADED_SIGNALS")
        fail_safe = rules.on_degraded
        if high_value and rules.high_value_on_degraded is not None:
            fail_safe = rules.high_value_on_degraded
        spec = stricter(spec, fail_safe)

    if override is not None:
        tightened = spec.require_at_least(override.min_assurance)
        if override.deny_from_score is not None and assessment.score >= override.deny_from_score:
            tightened = stricter(tightened, DENY)
        if tightened != spec:
            reasons.append("CONSUMER_POLICY_APPLIED")
            spec = tightened

    floored = spec.require_at_least(floor.min_assurance)
    if floored != spec:
        reasons.append("SECURITY_FLOOR_APPLIED")
        spec = floored
    if floor.block_on_reasons.intersection(assessment.reason_codes):
        block = OutcomeSpec(outcome=floor.block_outcome)
        if stricter(spec, block) != spec:
            reasons.append("SECURITY_FLOOR_BLOCK")
            spec = block
    if floor.deny_from_score is not None and assessment.score >= floor.deny_from_score:
        if spec != DENY:
            reasons.append("SECURITY_FLOOR_DENY")
        spec = DENY

    return PolicyResult(
        outcome=spec.outcome,
        required_assurance=spec.required_assurance,
        policy_version=policy.version,
        reason_codes=tuple(reasons),
    )


_L = AssuranceLevel

POLICY_V1 = Policy(
    version="policy-v1",
    use_cases={
        UseCase.LOGIN: UseCasePolicy(
            bands=(
                ScoreBand(max_score=29, spec=ALLOW),
                ScoreBand(max_score=59, spec=step_up(_L.LOW)),
                ScoreBand(max_score=79, spec=step_up(_L.SUBSTANTIAL)),
                ScoreBand(max_score=100, spec=step_up(_L.HIGH)),
            ),
            min_confidence=0.7,
            on_degraded=step_up(_L.SUBSTANTIAL),
        ),
        UseCase.PIX: UseCasePolicy(
            bands=(
                ScoreBand(max_score=29, spec=ALLOW),
                ScoreBand(max_score=59, spec=step_up(_L.SUBSTANTIAL)),
                ScoreBand(max_score=79, spec=step_up(_L.HIGH)),
                ScoreBand(max_score=100, spec=DENY),
            ),
            min_confidence=0.7,
            on_degraded=step_up(_L.SUBSTANTIAL),
            high_value_from_brl=Decimal("1000.00"),
            high_value_min_assurance=_L.SUBSTANTIAL,
            high_value_on_degraded=DENY,
        ),
        UseCase.CREDIT_REQUEST: UseCasePolicy(
            bands=(
                ScoreBand(max_score=29, spec=ALLOW),
                ScoreBand(max_score=59, spec=step_up(_L.SUBSTANTIAL)),
                ScoreBand(max_score=79, spec=step_up(_L.HIGH)),
                ScoreBand(max_score=100, spec=REVIEW),
            ),
            min_confidence=0.7,
            on_degraded=REVIEW,
        ),
        UseCase.PROFILE_CHANGE: UseCasePolicy(
            bands=(
                ScoreBand(max_score=29, spec=ALLOW),
                ScoreBand(max_score=59, spec=step_up(_L.HIGH)),
                ScoreBand(max_score=100, spec=REVIEW),
            ),
            min_confidence=0.7,
            on_degraded=step_up(_L.HIGH),
        ),
    },
)
