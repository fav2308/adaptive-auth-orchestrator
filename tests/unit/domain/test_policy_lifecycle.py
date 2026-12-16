from datetime import UTC, datetime

import pytest

from orchestrator.domain.enums import AssuranceLevel, UseCase
from orchestrator.domain.policy import POLICY_V1, ScoreBand, UseCasePolicy, step_up
from orchestrator.domain.policy_lifecycle import (
    PolicyLifecycleError,
    PolicySet,
    PolicyStatus,
    check_registration,
    content_hash,
    derive_statuses,
    plan_transition,
    policy_set,
    registration,
)

AT = datetime(2026, 12, 15, tzinfo=UTC)
D, S, A, R = PolicyStatus.DRAFT, PolicyStatus.SHADOW, PolicyStatus.ACTIVE, PolicyStatus.RETIRED


def _move(statuses: dict[str, PolicyStatus], version: str, target: PolicyStatus) -> list[str]:
    changes = plan_transition(statuses, version, target, "po", AT)
    statuses.update(derive_statuses(changes))
    return [f"{t.version}:{t.from_status}->{t.to_status}" for t in changes]


def test_registration_is_immutable_per_label() -> None:
    assert check_registration(None, POLICY_V1) is True
    same = POLICY_V1.model_copy(update={"use_cases": dict(POLICY_V1.use_cases)})
    assert check_registration(POLICY_V1, same) is False  # same content, new object
    edited = POLICY_V1.model_copy(
        update={"use_cases": {**POLICY_V1.use_cases, **_stricter_login()}}
    )
    with pytest.raises(PolicyLifecycleError, match="immutable"):
        check_registration(POLICY_V1, edited)
    t = registration(POLICY_V1, "po", AT)
    assert (t.from_status, t.to_status, t.approved_by) == (None, D, "po")


def _stricter_login() -> dict[UseCase, UseCasePolicy]:
    return {
        UseCase.LOGIN: UseCasePolicy(
            bands=(ScoreBand(max_score=100, spec=step_up(AssuranceLevel.HIGH)),),
            min_confidence=0.7,
            on_degraded=step_up(AssuranceLevel.HIGH),
        )
    }


def test_content_hash_is_stable_and_sensitive() -> None:
    assert content_hash(POLICY_V1) == content_hash(POLICY_V1.model_copy())
    assert len(content_hash(POLICY_V1)) == 64
    assert content_hash(POLICY_V1) != content_hash(
        POLICY_V1.model_copy(update={"version": "policy-v9"})
    )


def test_full_lifecycle_with_rollback() -> None:
    statuses = {"v1": D, "v2": D}
    assert _move(statuses, "v1", A) == ["v1:draft->active"]
    assert _move(statuses, "v2", S) == ["v2:draft->shadow"]
    assert _move(statuses, "v2", A) == ["v1:active->retired", "v2:shadow->active"]
    # Rollback: a retired version can be activated again.
    assert _move(statuses, "v1", A) == ["v2:active->retired", "v1:retired->active"]
    assert statuses == {"v1": A, "v2": R}


def test_a_new_shadow_sends_the_previous_one_back_to_draft() -> None:
    statuses = {"v1": A, "v2": S, "v3": D}
    assert _move(statuses, "v3", S) == ["v2:shadow->draft", "v3:draft->shadow"]
    assert _move(statuses, "v3", D) == ["v3:shadow->draft"]


@pytest.mark.parametrize(
    ("current", "target", "message"),
    [
        (A, S, "cannot go from active to shadow"),
        (R, S, "cannot go from retired to shadow"),
        (A, D, "cannot go from active to draft"),
        (D, D, "already draft"),
        (A, A, "already active"),
        (A, R, "cannot go from active to retired"),
    ],
)
def test_forbidden_transitions(current: PolicyStatus, target: PolicyStatus, message: str) -> None:
    with pytest.raises(PolicyLifecycleError, match=message):
        plan_transition({"v1": current}, "v1", target, "po", AT)


def test_unknown_version_is_rejected() -> None:
    with pytest.raises(PolicyLifecycleError, match="not registered"):
        plan_transition({}, "v9", A, "po", AT)


def test_policy_set_needs_an_active_version() -> None:
    v2 = POLICY_V1.model_copy(update={"version": "policy-v2"})
    policies = {"policy-v1": POLICY_V1, "policy-v2": v2}
    assert policy_set(policies, {"policy-v1": D, "policy-v2": S}) is None
    only = policy_set(policies, {"policy-v1": A, "policy-v2": D})
    assert only == PolicySet(active=POLICY_V1)
    both = policy_set(policies, {"policy-v1": A, "policy-v2": S})
    assert both is not None
    assert both.shadow == v2
    with pytest.raises(ValueError, match="differ"):
        PolicySet(active=POLICY_V1, shadow=POLICY_V1)
