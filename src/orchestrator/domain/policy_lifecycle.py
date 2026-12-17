"""Policy versions and their lifecycle: draft -> shadow -> active (FR-4, product decision D).

* A policy version is **immutable**: its content is registered once under its label.
  Registering the same label with the same content is a no-op; with different content it is
  an error (publish a new label instead).
* Its status is derived from append-only transitions, each signed by ``approved_by``:

  ================  =====================================================
  to ``shadow``     from ``draft`` (any other shadow goes back to draft)
  to ``active``     from ``draft``, ``shadow`` or ``retired`` (rollback);
                    the current active version becomes ``retired``
  to ``draft``      from ``shadow`` (stop shadowing)
  ================  =====================================================

  There is no direct transition to ``retired``: some version is always active.
* The **active** version decides. The **shadow** version, if any, is evaluated on the same
  inputs and its result goes to the audit trail only, never to the response, the cost
  ledger or a challenge.
"""

import hashlib
import json
from collections.abc import Iterable, Mapping
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, model_validator

from orchestrator.domain.policy import Policy
from orchestrator.domain.primitives import FROZEN, Identifier, VersionLabel


class PolicyStatus(StrEnum):
    DRAFT = "draft"
    SHADOW = "shadow"
    ACTIVE = "active"
    RETIRED = "retired"


class PolicyLifecycleError(ValueError):
    """A registration or transition that the lifecycle does not allow."""


class PolicyTransition(BaseModel):
    """One status change. ``from_status`` is ``None`` for the registration (-> draft)."""

    model_config = FROZEN

    version: VersionLabel
    from_status: PolicyStatus | None
    to_status: PolicyStatus
    approved_by: Identifier
    changed_at: datetime


_ALLOWED_FROM: Mapping[PolicyStatus, frozenset[PolicyStatus]] = {
    PolicyStatus.SHADOW: frozenset({PolicyStatus.DRAFT}),
    PolicyStatus.ACTIVE: frozenset({PolicyStatus.DRAFT, PolicyStatus.SHADOW, PolicyStatus.RETIRED}),
    PolicyStatus.DRAFT: frozenset({PolicyStatus.SHADOW}),
}


#: Policy fields added after versions were registered. Left out of the hash when unset, so a
#: version registered before them keeps its hash.
_ADDED_LATER = (
    "sim_check",
    "otp_suspension",
    "face_enrollment",
    "new_account_pix_limit",
    "face_instead_of_review",
    "bureau_selfie",
)


def content_hash(policy: Policy) -> str:
    """SHA-256 of the canonical JSON of a policy (label included)."""
    data = policy.model_dump(mode="json")
    for key in _ADDED_LATER:
        if data.get(key) is None:
            data.pop(key, None)
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def check_registration(existing: Policy | None, proposed: Policy) -> bool:
    """``True`` if ``proposed`` is new, ``False`` if already registered identically."""
    if existing is None:
        return True
    if content_hash(existing) != content_hash(proposed):
        msg = (
            f"policy {proposed.version!r} is already registered with different content; "
            "versions are immutable, publish a new label"
        )
        raise PolicyLifecycleError(msg)
    return False


def registration(policy: Policy, approved_by: str, at: datetime) -> PolicyTransition:
    return PolicyTransition(
        version=policy.version,
        from_status=None,
        to_status=PolicyStatus.DRAFT,
        approved_by=approved_by,
        changed_at=at,
    )


def derive_statuses(transitions: Iterable[PolicyTransition]) -> dict[str, PolicyStatus]:
    """Current status of every version: the last transition (in order) wins."""
    statuses: dict[str, PolicyStatus] = {}
    for t in transitions:
        statuses[t.version] = t.to_status
    return statuses


def plan_transition(
    statuses: Mapping[str, PolicyStatus],
    version: str,
    target: PolicyStatus,
    approved_by: str,
    at: datetime,
) -> tuple[PolicyTransition, ...]:
    """The transitions that move ``version`` to ``target``, implied ones first."""
    current = statuses.get(version)
    if current is None:
        msg = f"policy {version!r} is not registered"
        raise PolicyLifecycleError(msg)
    if current is target:
        msg = f"policy {version!r} is already {target.value}"
        raise PolicyLifecycleError(msg)
    allowed = _ALLOWED_FROM.get(target, frozenset())
    if current not in allowed:
        msg = f"policy {version!r} cannot go from {current.value} to {target.value}"
        raise PolicyLifecycleError(msg)

    displaced = {
        PolicyStatus.ACTIVE: (PolicyStatus.ACTIVE, PolicyStatus.RETIRED),
        PolicyStatus.SHADOW: (PolicyStatus.SHADOW, PolicyStatus.DRAFT),
    }.get(target)
    changes: list[PolicyTransition] = []
    if displaced is not None:
        old, new = displaced
        changes.extend(
            PolicyTransition(
                version=other,
                from_status=old,
                to_status=new,
                approved_by=approved_by,
                changed_at=at,
            )
            for other, status in sorted(statuses.items())
            if status is old and other != version
        )
    changes.append(
        PolicyTransition(
            version=version,
            from_status=current,
            to_status=target,
            approved_by=approved_by,
            changed_at=at,
        )
    )
    return tuple(changes)


class PolicySet(BaseModel):
    """What the critical path reads, as one consistent snapshot."""

    model_config = FROZEN

    active: Policy
    shadow: Policy | None = None

    @model_validator(mode="after")
    def _distinct(self) -> "PolicySet":
        if self.shadow is not None and self.shadow.version == self.active.version:
            msg = "the shadow policy must differ from the active one"
            raise ValueError(msg)
        return self


def policy_set(
    policies: Mapping[str, Policy], statuses: Mapping[str, PolicyStatus]
) -> PolicySet | None:
    """Build the set from registered policies; ``None`` while nothing is active."""
    by_status = {status: version for version, status in statuses.items()}
    active = by_status.get(PolicyStatus.ACTIVE)
    if active is None:
        return None
    shadow = by_status.get(PolicyStatus.SHADOW)
    return PolicySet(
        active=policies[active], shadow=policies[shadow] if shadow is not None else None
    )
