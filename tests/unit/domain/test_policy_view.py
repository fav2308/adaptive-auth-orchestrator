"""Read-only policy view (ADR-0048): bands, floors, effective bands, shadow changes."""

from orchestrator.adapters.policy_registry_memory import POLICIES_DIR, load_policy_file
from orchestrator.domain.enums import AssuranceLevel, Outcome, UseCase
from orchestrator.domain.policy import (
    ALLOW,
    DENY,
    POLICY_V1,
    SECURITY_FLOORS,
    ScoreBand,
    UseCasePolicy,
    step_up,
)
from orchestrator.domain.policy_lifecycle import PolicySet
from orchestrator.domain.policy_view import (
    RULE_FIELDS,
    PolicyView,
    UseCaseView,
    effective_specs,
    policy_overview,
    policy_view,
    score_changes,
)
from orchestrator.domain.risk import MAX_SCORE

V4 = load_policy_file(POLICIES_DIR / "policy-v4.toml")


def _by_use_case(view: PolicyView, use_case: UseCase) -> UseCaseView:
    return next(u for u in view.use_cases if u.use_case is use_case)


def test_bands_and_floor_of_each_use_case() -> None:
    view = policy_view(POLICY_V1)
    assert view.version == "policy-v1"
    assert [u.use_case for u in view.use_cases] == list(UseCase)
    pix = _by_use_case(view, UseCase.PIX)
    assert pix.bands[0].from_score == 0 and pix.bands[-1].to_score == MAX_SCORE
    assert all(
        b.from_score == a.to_score + 1 for a, b in zip(pix.bands, pix.bands[1:], strict=False)
    )
    assert pix.floor.deny_from_score == 90 and pix.floor.min_assurance == "low"
    assert pix.floor.block_on_reasons == ["KYC_REJECTED"]
    # The floor turns the policy's allow band into a low step-up, and denies from 90.
    assert pix.effective[0].spec.outcome is Outcome.STEP_UP
    assert pix.effective[0].spec.assurance == "low"
    assert pix.effective[-1].from_score == 80  # policy-v1 already denies from 80
    assert pix.effective[-1].spec.outcome is Outcome.DENY
    login = _by_use_case(view, UseCase.LOGIN)
    assert login.effective == login.bands  # floor "none" changes nothing
    assert view.rules == []


def test_effective_specs_apply_minimum_and_automatic_deny() -> None:
    rules = UseCasePolicy(
        bands=(
            ScoreBand(max_score=50, spec=ALLOW),
            ScoreBand(max_score=100, spec=step_up(AssuranceLevel.LOW)),
        ),
        min_confidence=0.7,
        on_degraded=DENY,
    )
    specs = effective_specs(rules, SECURITY_FLOORS[UseCase.PROFILE_CHANGE])
    assert specs[0] == step_up(AssuranceLevel.SUBSTANTIAL)
    specs = effective_specs(rules, SECURITY_FLOORS[UseCase.PIX])
    assert specs[89] == step_up(AssuranceLevel.LOW) and specs[90] == DENY


def test_rules_are_listed_when_the_policy_has_them() -> None:
    view = policy_view(V4)
    names = [r.name for r in view.rules]
    assert "new_account_pix_limit" in names
    assert names == [n for n in RULE_FIELDS if n in names]  # in the decision's order
    limit = next(r for r in view.rules if r.name == "new_account_pix_limit")
    assert limit.settings


def test_shadow_changes_are_score_ranges() -> None:
    assert score_changes(POLICY_V1, POLICY_V1) == []
    changes = score_changes(POLICY_V1, V4)
    for change in changes:
        assert change.from_score <= change.to_score
        assert change.active != change.shadow
    overview = policy_overview(PolicySet(active=POLICY_V1, shadow=V4))
    assert overview.shadow is not None and overview.shadow.version == V4.version
    assert overview.changes == changes
    alone = policy_overview(PolicySet(active=POLICY_V1))
    assert alone.shadow is None and alone.changes == []


def test_a_band_change_shows_as_one_range() -> None:
    pix = POLICY_V1.use_cases[UseCase.PIX]
    bands = (
        ScoreBand(max_score=19, spec=ALLOW),
        ScoreBand(max_score=59, spec=step_up(AssuranceLevel.SUBSTANTIAL)),
        *pix.bands[2:],
    )
    shadow = POLICY_V1.model_copy(
        update={
            "version": "policy-shadow",
            "use_cases": {
                **POLICY_V1.use_cases,
                UseCase.PIX: pix.model_copy(update={"bands": bands}),
            },
        }
    )
    (change,) = score_changes(POLICY_V1, shadow)
    assert (change.use_case, change.from_score, change.to_score) == (UseCase.PIX, 20, 29)
    assert change.active.assurance == "low" and change.shadow.assurance == "substantial"
