"""Bounded policy diffs proposed by the policy optimizer (Phase 3 step 10, ADR-0022).

A diff replaces the score bands of **one** use case. Nothing else of the policy can change:
confidence thresholds, the fail-safe matrix and the high-value rules stay human-owned, and the
security floors live in code (FR-11), out of any policy.

:func:`check_diff` is deterministic and runs before any backtest. A diff is rejected when:

* it changes nothing, or its bands are not a valid band list;
* it moves the outcome of more than ``MAX_CHANGED_SCORES`` scores, or moves any score by more
  than ``MAX_RANK_SHIFT`` ranks on the strictness scale (allow < step_up:low <
  step_up:substantial < step_up:high < manual_review < deny);
* a changed score gets an outcome weaker than the security floor of the use case (below its
  minimum assurance, or not ``deny`` from its ``deny_from_score``). The floor is applied at
  decision time anyway; the check keeps drafts from *writing* rules the floor would override.
"""

import hashlib
import json
from collections.abc import Mapping

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from orchestrator.domain.enums import AssuranceLevel, Outcome, UseCase
from orchestrator.domain.policy import (
    SECURITY_FLOORS,
    OutcomeSpec,
    Policy,
    ScoreBand,
    SecurityFloor,
    UseCasePolicy,
)
from orchestrator.domain.risk import MAX_SCORE

MAX_CHANGED_SCORES = 20
MAX_RANK_SHIFT = 2
MAX_BANDS = 8


def parse_outcome(text: str) -> OutcomeSpec:
    """``"allow"`` / ``"deny"`` / ``"manual_review"`` / ``"step_up:<low|substantial|high>"``."""
    outcome, _, level = text.strip().lower().partition(":")
    try:
        spec = Outcome(outcome)
        assurance = AssuranceLevel[level.upper()] if level else AssuranceLevel.NONE
        return OutcomeSpec(outcome=spec, required_assurance=assurance)
    except (KeyError, ValueError):
        msg = f"unknown outcome {text!r}"
        raise ValueError(msg) from None


def format_outcome(spec: OutcomeSpec) -> str:
    if spec.outcome is Outcome.STEP_UP:
        return f"step_up:{spec.required_assurance.name.lower()}"
    return spec.outcome.value


def rank(spec: OutcomeSpec) -> int:
    """Position on the strictness scale (0 = allow ... 5 = deny)."""
    if spec.outcome is Outcome.STEP_UP:
        return int(spec.required_assurance)
    return {Outcome.ALLOW: 0, Outcome.MANUAL_REVIEW: 4, Outcome.DENY: 5}[spec.outcome]


class BandSpec(BaseModel):
    """One band as the model writes it: scores up to ``max_score`` get ``outcome``."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    max_score: int = Field(ge=0, le=MAX_SCORE)
    outcome: str = Field(min_length=1, max_length=32)


class PolicySuggestion(BaseModel):
    """The optimizer's answer: new bands for the use case and why."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    bands: tuple[BandSpec, ...] = Field(min_length=1, max_length=MAX_BANDS)
    rationale: str = Field(min_length=1, max_length=2000)
    expected_effect: str = Field(default="", max_length=1000)


class PolicyDiffError(ValueError):
    """A diff the optimizer may not submit; ``violations`` says why."""

    def __init__(self, violations: list[str]) -> None:
        super().__init__("; ".join(violations))
        self.violations = violations


def bands_view(rules: UseCasePolicy) -> list[dict[str, int | str]]:
    """Bands as ``{"max_score", "outcome"}`` dicts (the format of policy files)."""
    return [{"max_score": b.max_score, "outcome": format_outcome(b.spec)} for b in rules.bands]


def floor_view(floor: SecurityFloor) -> dict[str, object]:
    return {
        "min_assurance": floor.min_assurance.name.lower(),
        "deny_from_score": floor.deny_from_score,
        "block_on_reasons": sorted(floor.block_on_reasons),
        "block_outcome": floor.block_outcome.value,
    }


def _per_score(bands: tuple[ScoreBand, ...]) -> list[OutcomeSpec]:
    return [next(b.spec for b in bands if s <= b.max_score) for s in range(MAX_SCORE + 1)]


def _below_floor(spec: OutcomeSpec, score: int, floor: SecurityFloor) -> bool:
    if spec.require_at_least(floor.min_assurance) != spec:
        return True
    return (
        floor.deny_from_score is not None
        and score >= floor.deny_from_score
        and spec.outcome is not Outcome.DENY
    )


def weakened_below_floor(
    before: tuple[ScoreBand, ...], after: tuple[ScoreBand, ...], floor: SecurityFloor
) -> list[int]:
    """Scores whose outcome changes from ``before`` to ``after`` into one weaker than
    ``floor``. Unchanged scores do not count: the engine applies the floor at decision time."""
    old, new = _per_score(before), _per_score(after)
    return [s for s in range(MAX_SCORE + 1) if old[s] != new[s] and _below_floor(new[s], s, floor)]


class PolicyDiff(BaseModel):
    """New bands for one use case of ``base_version``."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    base_version: str
    use_case: UseCase
    before: tuple[ScoreBand, ...]
    after: tuple[ScoreBand, ...]

    def changed_scores(self) -> list[int]:
        old, new = _per_score(self.before), _per_score(self.after)
        return [s for s in range(MAX_SCORE + 1) if old[s] != new[s]]

    def summary(self) -> dict[str, object]:
        old, new = _per_score(self.before), _per_score(self.after)
        changed = self.changed_scores()
        return {
            "use_case": self.use_case.value,
            "changed_scores": len(changed),
            "stricter_scores": sum(1 for s in changed if rank(new[s]) > rank(old[s])),
            "looser_scores": sum(1 for s in changed if rank(new[s]) < rank(old[s])),
            "before": [
                {"max_score": b.max_score, "outcome": format_outcome(b.spec)} for b in self.before
            ],
            "after": [
                {"max_score": b.max_score, "outcome": format_outcome(b.spec)} for b in self.after
            ],
        }


def build_diff(base: Policy, use_case: UseCase, suggestion: PolicySuggestion) -> PolicyDiff:
    """Turn the model's bands into a diff. Raises ``PolicyDiffError`` on malformed bands."""
    try:
        after = tuple(
            ScoreBand(max_score=b.max_score, spec=parse_outcome(b.outcome))
            for b in suggestion.bands
        )
        rules = base.use_cases[use_case].model_copy(update={"bands": after})
        UseCasePolicy.model_validate(rules.model_dump())
    except (ValueError, ValidationError) as exc:
        raise PolicyDiffError([f"invalid bands: {exc}"]) from exc
    return PolicyDiff(
        base_version=base.version,
        use_case=use_case,
        before=base.use_cases[use_case].bands,
        after=after,
    )


def check_diff(
    diff: PolicyDiff,
    floors: Mapping[UseCase, SecurityFloor] = SECURITY_FLOORS,
    *,
    max_changed_scores: int = MAX_CHANGED_SCORES,
    max_rank_shift: int = MAX_RANK_SHIFT,
) -> list[str]:
    """Why ``diff`` may not be submitted (empty when it may)."""
    old, new = _per_score(diff.before), _per_score(diff.after)
    changed = diff.changed_scores()
    if not changed:
        return ["the diff changes no outcome"]
    violations = []
    if len(changed) > max_changed_scores:
        violations.append(f"{len(changed)} scores change outcome; at most {max_changed_scores} may")
    shifted = [s for s in changed if abs(rank(new[s]) - rank(old[s])) > max_rank_shift]
    if shifted:
        violations.append(
            f"scores {_ranges(shifted)} move more than {max_rank_shift} strictness ranks"
        )
    weak = weakened_below_floor(diff.before, diff.after, floors[diff.use_case])
    if weak:
        violations.append(f"scores {_ranges(weak)} would be weaker than the security floor")
    return violations


def apply_diff(base: Policy, diff: PolicyDiff) -> Policy:
    """The candidate policy, labelled ``<base>-opt-<hash>`` from its content."""
    if diff.base_version != base.version:
        msg = f"diff is for {diff.base_version!r}, not {base.version!r}"
        raise PolicyDiffError([msg])
    use_cases = dict(base.use_cases)
    use_cases[diff.use_case] = use_cases[diff.use_case].model_copy(update={"bands": diff.after})
    draft = Policy(version=base.version, use_cases=use_cases)
    canonical = json.dumps(draft.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(canonical.encode()).hexdigest()[:8]
    return Policy(version=f"{base.version[:18]}-opt-{digest}", use_cases=use_cases)


def _ranges(scores: list[int]) -> str:
    parts: list[str] = []
    start = prev = scores[0]
    for s in [*scores[1:], None]:
        if s is not None and s == prev + 1:
            prev = s
            continue
        parts.append(str(start) if start == prev else f"{start}-{prev}")
        if s is not None:
            start = prev = s
    return ",".join(parts)
