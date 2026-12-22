"""Consumer registry entity and consumption-context validation (FR-1, FR-11, ADR-0003).

A consumer can carry per-use-case policy overrides. They can only make a decision stricter
(raise the minimum assurance, deny from a lower score); the security floor of the use case
is still applied after them (CLAUDE.md rule 8).

The registry is versioned: every change is a new version with its approver, and decisions
record the version they used.
"""

from collections.abc import Mapping
from enum import StrEnum

from pydantic import BaseModel, Field, model_validator

from orchestrator.domain.context import ConsumptionContext
from orchestrator.domain.enums import AssuranceLevel, UseCase
from orchestrator.domain.errors import ConsumerRejectedError
from orchestrator.domain.primitives import BRL, FROZEN, Identifier
from orchestrator.domain.risk import MAX_SCORE


class ConsumerRejection(StrEnum):
    UNKNOWN_CONSUMER = "UNKNOWN_CONSUMER"
    CONSUMER_INACTIVE = "CONSUMER_INACTIVE"
    COST_CENTER_MISMATCH = "COST_CENTER_MISMATCH"
    BUSINESS_UNIT_MISMATCH = "BUSINESS_UNIT_MISMATCH"
    USE_CASE_NOT_ALLOWED = "USE_CASE_NOT_ALLOWED"
    CONSUMER_MISMATCH = "CONSUMER_MISMATCH"


class ConsumerPolicyOverride(BaseModel):
    """Stricter-only knobs a consumer may set for one use case.

    There is deliberately no knob that could relax a decision: anything here can only move
    the outcome towards more friction or denial.
    """

    model_config = FROZEN

    #: Raise the minimum assurance (``allow`` becomes ``step_up`` at this level).
    min_assurance: AssuranceLevel = AssuranceLevel.NONE
    #: Deny from this score on, even where the base policy would step up.
    deny_from_score: int | None = Field(default=None, ge=0, le=MAX_SCORE)

    @model_validator(mode="after")
    def _not_empty(self) -> "ConsumerPolicyOverride":
        if self.min_assurance is AssuranceLevel.NONE and self.deny_from_score is None:
            msg = "an override must set min_assurance or deny_from_score"
            raise ValueError(msg)
        return self


class Consumer(BaseModel):
    """A registered journey owner that may call the orchestrator and pays for it."""

    model_config = FROZEN

    consumer_id: Identifier
    cost_center: Identifier
    business_unit: Identifier
    allowed_use_cases: frozenset[UseCase] = Field(min_length=1)
    monthly_budget_brl: BRL
    active: bool = True
    policy_overrides: Mapping[UseCase, ConsumerPolicyOverride] = Field(default_factory=dict)
    #: A SYNTHETIC demo consumer (ADR-0052 §3): the only kind for which simulator directives
    #: of demo scenarios may ever apply. It changes nothing else.
    demo: bool = False
    #: Registry version of this record and who approved it.
    version: int = Field(default=1, ge=1)
    approved_by: Identifier = "repository"

    @model_validator(mode="after")
    def _overrides_for_allowed_use_cases(self) -> "Consumer":
        extra = set(self.policy_overrides) - self.allowed_use_cases
        if extra:
            msg = f"policy override for use cases the consumer cannot call: {sorted(extra)}"
            raise ValueError(msg)
        return self

    def same_content(self, other: "Consumer") -> bool:
        """Equal registry data, ignoring version and approver."""
        ignore = {"version", "approved_by"}
        return self.model_dump(exclude=ignore) == other.model_dump(exclude=ignore)

    def override_for(self, use_case: UseCase) -> ConsumerPolicyOverride | None:
        return self.policy_overrides.get(use_case)


def validate_context(context: ConsumptionContext, consumer: Consumer | None) -> Consumer:
    """Accept the context only if it matches a registered, active consumer.

    The declared ``cost_center`` and ``business_unit`` must match the registry so a caller
    cannot push its cost onto someone else's cost center.
    """
    if consumer is None:
        raise ConsumerRejectedError(
            ConsumerRejection.UNKNOWN_CONSUMER,
            f"consumer {context.consumer_id!r} is not registered",
        )
    if not consumer.active:
        raise ConsumerRejectedError(
            ConsumerRejection.CONSUMER_INACTIVE, f"consumer {consumer.consumer_id!r} is inactive"
        )
    if context.cost_center != consumer.cost_center:
        raise ConsumerRejectedError(
            ConsumerRejection.COST_CENTER_MISMATCH,
            "cost_center does not match the consumer registry",
        )
    if context.business_unit != consumer.business_unit:
        raise ConsumerRejectedError(
            ConsumerRejection.BUSINESS_UNIT_MISMATCH,
            "business_unit does not match the consumer registry",
        )
    if context.use_case not in consumer.allowed_use_cases:
        raise ConsumerRejectedError(
            ConsumerRejection.USE_CASE_NOT_ALLOWED,
            f"use_case {context.use_case} is not allowed for consumer {consumer.consumer_id!r}",
        )
    return consumer


def next_version(current: Consumer | None, proposed: Consumer) -> Consumer | None:
    """The record to append for ``proposed``, or ``None`` if nothing changed."""
    if current is None:
        return proposed.model_copy(update={"version": 1})
    if current.same_content(proposed):
        return None
    return proposed.model_copy(update={"version": current.version + 1})
