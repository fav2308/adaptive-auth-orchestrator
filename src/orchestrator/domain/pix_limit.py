"""New-account Pix limit (rule fine-tuning, block 2, decision C; ADR-0028).

Mule accounts are opened to receive and pass on stolen money quickly. Product-owner decision:
a Pix from an account younger than ``max_account_age_days`` that takes the account's Pix
total in the rolling ``window_hours`` over ``limit_brl`` is put on hold and sent to manual
review. The window counts the Pix that went through or were stepped up.

Fail safe: an unknown account age (bureau down) is treated as new, and a new account whose
window cannot be read (counter down) also goes to review. Pure: the counter lives in a port.
"""

from decimal import Decimal

from pydantic import BaseModel, Field

from orchestrator.domain.decision import Decision
from orchestrator.domain.enums import AssuranceLevel, Outcome, UseCase
from orchestrator.domain.events import AuthEvent
from orchestrator.domain.primitives import BRL, FROZEN

#: The Pix takes a new account over its limit in the window.
NEW_ACCOUNT_PIX_LIMIT = "NEW_ACCOUNT_PIX_LIMIT"
#: The account is new and its window could not be read: review rather than guess.
NEW_ACCOUNT_PIX_VOLUME_UNAVAILABLE = "NEW_ACCOUNT_PIX_VOLUME_UNAVAILABLE"
#: Outcomes whose Pix counts toward the window: it went through or may go through.
COUNTED_OUTCOMES: frozenset[Outcome] = frozenset({Outcome.ALLOW, Outcome.STEP_UP})


class NewAccountPixLimit(BaseModel):
    """Part of a policy: hold the Pix of new accounts above a rolling limit."""

    model_config = FROZEN

    max_account_age_days: int = Field(ge=1, le=365)
    limit_brl: BRL = Field(gt=Decimal(0))
    window_hours: int = Field(ge=1, le=168)


def applies(rule: NewAccountPixLimit, event: AuthEvent, account_age_days: int | None) -> bool:
    """A Pix with a value from a new account (unknown age counts as new: fail safe)."""
    if event.context.use_case is not UseCase.PIX or event.value_brl is None:
        return False
    return account_age_days is None or account_age_days < rule.max_account_age_days


def limit_reason(
    rule: NewAccountPixLimit, value_brl: Decimal, window_total_brl: Decimal | None
) -> str | None:
    """Why the Pix goes to review, if it does. ``None`` total: the counter did not answer."""
    if window_total_brl is None:
        return NEW_ACCOUNT_PIX_VOLUME_UNAVAILABLE
    if window_total_brl + value_brl > rule.limit_brl:
        return NEW_ACCOUNT_PIX_LIMIT
    return None


def hold_for_review(decision: Decision, reason: str) -> Decision:
    """Put an allowed or stepped-up Pix on hold; a deny or a review is already stricter."""
    if decision.outcome not in COUNTED_OUTCOMES:
        return decision
    return decision.model_copy(
        update={
            "outcome": Outcome.MANUAL_REVIEW,
            "required_assurance": AssuranceLevel.NONE,
            "selected_factor": None,
            "reason_codes": (*decision.reason_codes, reason),
        }
    )
