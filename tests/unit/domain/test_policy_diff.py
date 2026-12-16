"""Bounded policy diffs: one use case's bands, small moves, never below the floor."""

import pytest

from orchestrator.domain.enums import AssuranceLevel, Outcome, UseCase
from orchestrator.domain.policy import POLICY_V1, OutcomeSpec
from orchestrator.domain.policy_diff import (
    BandSpec,
    PolicyDiffError,
    PolicySuggestion,
    apply_diff,
    bands_view,
    build_diff,
    check_diff,
    format_outcome,
    parse_outcome,
    rank,
)


def _suggest(*bands: tuple[int, str]) -> PolicySuggestion:
    return PolicySuggestion(
        bands=tuple(BandSpec(max_score=m, outcome=o) for m, o in bands), rationale="r"
    )


LOGIN_V1 = ((29, "allow"), (59, "step_up:low"), (79, "step_up:substantial"), (100, "step_up:high"))


@pytest.mark.parametrize(
    ("text", "outcome", "level", "expected_rank"),
    [
        ("allow", Outcome.ALLOW, AssuranceLevel.NONE, 0),
        ("step_up:low", Outcome.STEP_UP, AssuranceLevel.LOW, 1),
        (" STEP_UP:Substantial ", Outcome.STEP_UP, AssuranceLevel.SUBSTANTIAL, 2),
        ("step_up:high", Outcome.STEP_UP, AssuranceLevel.HIGH, 3),
        ("manual_review", Outcome.MANUAL_REVIEW, AssuranceLevel.NONE, 4),
        ("deny", Outcome.DENY, AssuranceLevel.NONE, 5),
    ],
)
def test_outcomes_parse_format_and_rank(
    text: str, outcome: Outcome, level: AssuranceLevel, expected_rank: int
) -> None:
    spec = parse_outcome(text)
    assert spec == OutcomeSpec(outcome=outcome, required_assurance=level)
    assert parse_outcome(format_outcome(spec)) == spec
    assert rank(spec) == expected_rank


@pytest.mark.parametrize("text", ["maybe", "step_up", "step_up:extreme", "allow:low"])
def test_unknown_outcomes(text: str) -> None:
    with pytest.raises(ValueError, match="unknown outcome"):
        parse_outcome(text)


def test_small_stricter_change_is_accepted_and_applied() -> None:
    suggestion = _suggest((24, "allow"), (29, "step_up:low"), *LOGIN_V1[1:])
    diff = build_diff(POLICY_V1, UseCase.LOGIN, suggestion)
    assert diff.changed_scores() == [25, 26, 27, 28, 29]
    assert check_diff(diff) == []
    summary = diff.summary()
    assert (summary["changed_scores"], summary["stricter_scores"], summary["looser_scores"]) == (
        5,
        5,
        0,
    )
    candidate = apply_diff(POLICY_V1, diff)
    assert candidate.version.startswith("policy-v1-opt-")
    assert len(candidate.version) == len("policy-v1-opt-") + 8
    assert bands_view(candidate.use_cases[UseCase.LOGIN])[:2] == [
        {"max_score": 24, "outcome": "allow"},
        {"max_score": 29, "outcome": "step_up:low"},
    ]
    # Only that use case changes; the label depends on the content only.
    for use_case in set(UseCase) - {UseCase.LOGIN}:
        assert candidate.use_cases[use_case] == POLICY_V1.use_cases[use_case]
    assert apply_diff(POLICY_V1, diff) == candidate


def test_no_change_too_many_scores_and_big_jumps_are_rejected() -> None:
    same = build_diff(POLICY_V1, UseCase.LOGIN, _suggest(*LOGIN_V1))
    assert check_diff(same) == ["the diff changes no outcome"]

    wide = build_diff(
        POLICY_V1, UseCase.LOGIN, _suggest((9, "allow"), (29, "step_up:low"), *LOGIN_V1[1:])
    )
    assert check_diff(wide) == []  # exactly 20 scores, one rank each
    assert check_diff(wide, max_changed_scores=19) == ["20 scores change outcome; at most 19 may"]

    jump = build_diff(
        POLICY_V1, UseCase.LOGIN, _suggest((27, "allow"), (29, "deny"), *LOGIN_V1[1:])
    )
    assert check_diff(jump) == ["scores 28-29 move more than 2 strictness ranks"]


def test_changes_below_the_security_floor_are_rejected() -> None:
    # Profile change floor: substantial. Pix floor: deny from 90.
    profile = build_diff(
        POLICY_V1,
        UseCase.PROFILE_CHANGE,
        _suggest((24, "allow"), (29, "step_up:low"), (59, "step_up:high"), (100, "manual_review")),
    )
    assert check_diff(profile) == ["scores 25-29 would be weaker than the security floor"]
    pix_bands = bands_view(POLICY_V1.use_cases[UseCase.PIX])
    assert pix_bands[-1] == {"max_score": 100, "outcome": "deny"}
    pix = build_diff(
        POLICY_V1,
        UseCase.PIX,
        _suggest(
            *((int(b["max_score"]), str(b["outcome"])) for b in pix_bands[:-2]),
            (88, "step_up:high"),
            (91, "manual_review"),
            (100, "deny"),
        ),
    )
    assert check_diff(pix) == ["scores 90-91 would be weaker than the security floor"]


def test_malformed_bands_and_foreign_base() -> None:
    with pytest.raises(PolicyDiffError, match="invalid bands"):
        build_diff(POLICY_V1, UseCase.LOGIN, _suggest((50, "allow"), (40, "deny")))
    with pytest.raises(PolicyDiffError, match="invalid bands"):
        build_diff(POLICY_V1, UseCase.LOGIN, _suggest((50, "allow"), (90, "deny")))
    with pytest.raises(PolicyDiffError, match="invalid bands"):
        build_diff(POLICY_V1, UseCase.LOGIN, _suggest((100, "maybe")))
    diff = build_diff(
        POLICY_V1, UseCase.LOGIN, _suggest((24, "allow"), (29, "step_up:low"), *LOGIN_V1[1:])
    )
    other = POLICY_V1.model_copy(update={"version": "policy-x"})
    with pytest.raises(PolicyDiffError, match="not 'policy-x'"):
        apply_diff(other, diff)


def test_scattered_scores_are_reported_as_ranges() -> None:
    diff = build_diff(
        POLICY_V1,
        UseCase.LOGIN,
        _suggest(
            (10, "allow"), (11, "deny"), (20, "allow"), (22, "deny"), (29, "allow"), *LOGIN_V1[1:]
        ),
    )
    assert check_diff(diff) == ["scores 11,21-22 move more than 2 strictness ranks"]
