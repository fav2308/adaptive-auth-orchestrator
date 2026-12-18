"""Read-only view of the policies in force, for the operator dashboard (ADR-0048).

The lifecycle (register, shadow, activate) stays in the CLI with a named approver
(product decision B); this only shows what the critical path reads:

* per use case, the policy's score bands, its fail-safe and high-value rules, and the
  security floor (in code, not overridable, CLAUDE.md rule 8);
* the **effective** bands: the policy's bands after the floor, score by score, merged back
  into ranges, which is what a decision without a consumer override gets;
* the policy-wide rules (SIM check, OTP suspension, face, Pix limit...) as recorded;
* with a shadow version, the score ranges whose effective outcome would change.
"""

from collections.abc import Mapping

from pydantic import BaseModel, Field, JsonValue

from orchestrator.domain.enums import AssuranceLevel, Outcome, UseCase
from orchestrator.domain.policy import (
    DENY,
    SECURITY_FLOORS,
    OutcomeSpec,
    Policy,
    SecurityFloor,
    UseCasePolicy,
)
from orchestrator.domain.policy_lifecycle import PolicySet
from orchestrator.domain.primitives import BRL, FROZEN, VersionLabel
from orchestrator.domain.risk import MAX_SCORE

#: Policy-wide rules, in the order the decision applies them.
RULE_FIELDS: tuple[str, ...] = (
    "new_account_pix_limit",
    "face_enrollment",
    "face_instead_of_review",
    "bureau_selfie",
    "sim_check",
    "otp_suspension",
)


def assurance_name(level: AssuranceLevel) -> str:
    return level.name.lower()


class OutcomeView(BaseModel):
    model_config = FROZEN

    outcome: Outcome
    #: ``none``, ``low``, ``substantial`` or ``high``; above ``none`` only for ``step_up``.
    assurance: str


def outcome_view(spec: OutcomeSpec) -> OutcomeView:
    return OutcomeView(outcome=spec.outcome, assurance=assurance_name(spec.required_assurance))


class BandView(BaseModel):
    model_config = FROZEN

    from_score: int = Field(ge=0, le=MAX_SCORE)
    to_score: int = Field(ge=0, le=MAX_SCORE)
    spec: OutcomeView


class FloorView(BaseModel):
    model_config = FROZEN

    min_assurance: str
    deny_from_score: int | None
    block_on_reasons: list[str]
    block_outcome: Outcome


class UseCaseView(BaseModel):
    model_config = FROZEN

    use_case: UseCase
    bands: list[BandView]
    #: The bands after the security floor: what a decision gets without a consumer override.
    effective: list[BandView]
    min_confidence: float
    on_degraded: OutcomeView
    high_value_from_brl: BRL | None
    high_value_min_assurance: str
    high_value_on_degraded: OutcomeView | None
    floor: FloorView


class RuleView(BaseModel):
    model_config = FROZEN

    name: str
    settings: dict[str, JsonValue]


class PolicyView(BaseModel):
    model_config = FROZEN

    version: VersionLabel
    use_cases: list[UseCaseView]
    rules: list[RuleView]


class ScoreChange(BaseModel):
    """A score range whose effective outcome differs between the active and shadow policy."""

    model_config = FROZEN

    use_case: UseCase
    from_score: int
    to_score: int
    active: OutcomeView
    shadow: OutcomeView


class PolicyOverview(BaseModel):
    model_config = FROZEN

    active: PolicyView
    shadow: PolicyView | None
    #: Empty without a shadow, or when the shadow decides every score as the active one.
    changes: list[ScoreChange]


def _merge(specs: list[OutcomeSpec]) -> list[BandView]:
    """Scores 0..MAX_SCORE with one spec each, merged into contiguous ranges."""
    bands: list[BandView] = []
    start = 0
    for score in range(1, MAX_SCORE + 2):
        if score > MAX_SCORE or specs[score] != specs[start]:
            bands.append(
                BandView(from_score=start, to_score=score - 1, spec=outcome_view(specs[start]))
            )
            start = score
    return bands


def effective_specs(rules: UseCasePolicy, floor: SecurityFloor) -> list[OutcomeSpec]:
    """The outcome of each score after the floor's minimum assurance and automatic deny (the
    floor's hard blocks depend on reason codes, not on the score, and are listed apart)."""
    specs = []
    for score in range(MAX_SCORE + 1):
        spec = rules.band_for(score).require_at_least(floor.min_assurance)
        if floor.deny_from_score is not None and score >= floor.deny_from_score:
            spec = DENY
        specs.append(spec)
    return specs


def _bands(rules: UseCasePolicy) -> list[BandView]:
    bands, start = [], 0
    for band in rules.bands:
        bands.append(
            BandView(from_score=start, to_score=band.max_score, spec=outcome_view(band.spec))
        )
        start = band.max_score + 1
    return bands


def floor_view(floor: SecurityFloor) -> FloorView:
    return FloorView(
        min_assurance=assurance_name(floor.min_assurance),
        deny_from_score=floor.deny_from_score,
        block_on_reasons=sorted(floor.block_on_reasons),
        block_outcome=floor.block_outcome,
    )


def use_case_view(use_case: UseCase, rules: UseCasePolicy, floor: SecurityFloor) -> UseCaseView:
    return UseCaseView(
        use_case=use_case,
        bands=_bands(rules),
        effective=_merge(effective_specs(rules, floor)),
        min_confidence=rules.min_confidence,
        on_degraded=outcome_view(rules.on_degraded),
        high_value_from_brl=rules.high_value_from_brl,
        high_value_min_assurance=assurance_name(rules.high_value_min_assurance),
        high_value_on_degraded=(
            outcome_view(rules.high_value_on_degraded) if rules.high_value_on_degraded else None
        ),
        floor=floor_view(floor),
    )


def policy_view(
    policy: Policy, floors: Mapping[UseCase, SecurityFloor] = SECURITY_FLOORS
) -> PolicyView:
    rules = []
    for name in RULE_FIELDS:
        rule = getattr(policy, name)
        if rule is not None:
            rules.append(RuleView(name=name, settings=rule.model_dump(mode="json")))
    return PolicyView(
        version=policy.version,
        use_cases=[use_case_view(uc, policy.use_cases[uc], floors[uc]) for uc in UseCase],
        rules=rules,
    )


def score_changes(
    active: Policy, shadow: Policy, floors: Mapping[UseCase, SecurityFloor] = SECURITY_FLOORS
) -> list[ScoreChange]:
    changes = []
    for use_case in UseCase:
        floor = floors[use_case]
        old = effective_specs(active.use_cases[use_case], floor)
        new = effective_specs(shadow.use_cases[use_case], floor)
        start: int | None = None
        for score in range(MAX_SCORE + 2):
            differs = score <= MAX_SCORE and old[score] != new[score]
            same_run = (
                start is not None
                and differs
                and old[score] == old[start]
                and new[score] == new[start]
            )
            if start is not None and not same_run:
                changes.append(
                    ScoreChange(
                        use_case=use_case,
                        from_score=start,
                        to_score=score - 1,
                        active=outcome_view(old[start]),
                        shadow=outcome_view(new[start]),
                    )
                )
                start = None
            if differs and start is None:
                start = score
    return changes


def policy_overview(
    policies: PolicySet, floors: Mapping[UseCase, SecurityFloor] = SECURITY_FLOORS
) -> PolicyOverview:
    shadow = policies.shadow
    return PolicyOverview(
        active=policy_view(policies.active, floors),
        shadow=policy_view(shadow, floors) if shadow else None,
        changes=score_changes(policies.active, shadow, floors) if shadow else [],
    )
