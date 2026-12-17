"""Policy files (TOML), the in-memory policy registry and an in-memory lifecycle repository.

The SYNTHETIC policies shipped with the package live in ``orchestrator/catalogs/policies``.
"""

import tomllib
from collections.abc import Iterable
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from orchestrator.adapters.price_catalog_memory import CATALOGS_DIR
from orchestrator.domain.enums import AssuranceLevel, Outcome
from orchestrator.domain.policy import POLICY_V1, Policy
from orchestrator.domain.policy_lifecycle import (
    PolicySet,
    PolicyStatus,
    PolicyTransition,
    check_registration,
    derive_statuses,
    plan_transition,
    policy_set,
    registration,
)

POLICIES_DIR = CATALOGS_DIR / "policies"
SYNTHETIC_POLICY_FILES: tuple[Path, ...] = tuple(sorted(POLICIES_DIR.glob("*.toml")))
#: The version ``policies seed`` activates when nothing is active yet.
DEFAULT_ACTIVE_VERSION = POLICY_V1.version


def _level(name: str) -> AssuranceLevel:
    try:
        return AssuranceLevel[name.upper()]
    except KeyError:
        msg = f"unknown assurance level {name!r}"
        raise ValueError(msg) from None


def _spec(text: str) -> dict[str, Any]:
    """``"allow"`` / ``"deny"`` / ``"manual_review"`` / ``"step_up:<level>"``."""
    outcome, _, level = text.partition(":")
    spec: dict[str, Any] = {"outcome": Outcome(outcome)}
    if level:
        spec["required_assurance"] = _level(level)
    return spec


def _use_case(raw: dict[str, Any]) -> dict[str, Any]:
    parsed: dict[str, Any] = {
        "bands": [{"max_score": b["max_score"], "spec": _spec(b["outcome"])} for b in raw["bands"]],
        "min_confidence": float(raw["min_confidence"]),
        "on_degraded": _spec(raw["on_degraded"]),
    }
    if "high_value_from_brl" in raw:
        parsed["high_value_from_brl"] = Decimal(str(raw["high_value_from_brl"]))
    if "high_value_min_assurance" in raw:
        parsed["high_value_min_assurance"] = _level(raw["high_value_min_assurance"])
    if "high_value_on_degraded" in raw:
        parsed["high_value_on_degraded"] = _spec(raw["high_value_on_degraded"])
    unknown = set(raw) - {"bands", "min_confidence", "on_degraded", *parsed}
    if unknown:
        msg = f"unknown policy fields: {sorted(unknown)}"
        raise ValueError(msg)
    return parsed


#: Optional policy-wide sections (ADR-0026, ADR-0027, ADR-0028).
_SECTIONS = (
    "sim_check",
    "otp_suspension",
    "face_enrollment",
    "new_account_pix_limit",
    "face_instead_of_review",
    "bureau_selfie",
)


def load_policy_file(path: Path) -> Policy:
    """Parse a policy file. Money is read as Decimal, never float."""
    data = tomllib.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)
    unknown = set(data) - {"version", "use_cases", *_SECTIONS}
    if unknown:
        msg = f"unknown policy fields: {sorted(unknown)}"
        raise ValueError(msg)
    return Policy.model_validate(
        {
            "version": data["version"],
            "use_cases": {name: _use_case(raw) for name, raw in data["use_cases"].items()},
            **{section: data.get(section) for section in _SECTIONS},
        }
    )


class InMemoryPolicyRegistry:
    """Serves a fixed policy set (tests and the in-memory runtime)."""

    def __init__(self, policies: PolicySet | None = None) -> None:
        self._set = policies or PolicySet(active=POLICY_V1)

    def current(self) -> PolicySet:
        return self._set


class InMemoryPolicyRepository:
    """The lifecycle without a database (tests); same rules as the Postgres repository."""

    def __init__(self) -> None:
        self._policies: dict[str, Policy] = {}
        self._transitions: list[PolicyTransition] = []

    async def register(self, policy: Policy, approved_by: str, at: datetime) -> bool:
        if not check_registration(self._policies.get(policy.version), policy):
            return False
        self._policies[policy.version] = policy
        self._transitions.append(registration(policy, approved_by, at))
        return True

    async def transition(
        self, version: str, target: PolicyStatus, approved_by: str, at: datetime
    ) -> tuple[PolicyTransition, ...]:
        changes = plan_transition(self.statuses(), version, target, approved_by, at)
        self._transitions.extend(changes)
        return changes

    def statuses(self) -> dict[str, PolicyStatus]:
        return derive_statuses(self._transitions)

    async def overview(self) -> list[tuple[Policy, PolicyStatus]]:
        statuses = self.statuses()
        return [(self._policies[v], statuses[v]) for v in sorted(self._policies)]

    async def history(self) -> list[PolicyTransition]:
        return list(self._transitions)

    async def policy_set(self) -> PolicySet | None:
        return policy_set(self._policies, self.statuses())


def synthetic_policies() -> Iterable[Policy]:
    return (load_policy_file(path) for path in SYNTHETIC_POLICY_FILES)
