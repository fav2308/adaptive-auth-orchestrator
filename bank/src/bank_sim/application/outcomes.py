"""What the app receives for a state-changing action: never a reason code or a score."""

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from bank_sim.application.core import BankContext, SessionOut
from bank_sim.domain.models import Operation
from bank_sim.domain.money import Money
from bank_sim.domain.phone import mask_phone
from bank_sim.domain.why import SwitchReason, WhyCategory, switch_reason
from bank_sim.ports.orchestrator import ChallengeView, Decision

OTP_FACTORS = frozenset({"otp_sms", "otp_whatsapp"})


class Status(StrEnum):
    COMPLETED = "completed"
    CHALLENGE_REQUIRED = "challenge_required"
    DENIED = "denied"
    IN_REVIEW = "in_review"


#: The orchestrator's outcome (FR-4) to what the app shows.
STATUS_OF: dict[str, Status] = {
    "allow": Status.COMPLETED,
    "step_up": Status.CHALLENGE_REQUIRED,
    "deny": Status.DENIED,
    "manual_review": Status.IN_REVIEW,
}


class ChallengeOut(BaseModel):
    challenge_id: UUID
    #: ``transactional_password``, ``otp_sms``, ``otp_whatsapp``, ``face_biometrics`` or
    #: ``face_bureau_match`` (the selfie checked against the document base).
    factor: str
    #: ``pending``, ``passed``, ``failed`` or ``expired``.
    status: str
    dispatched: bool
    #: ``null`` until the orchestrator has reported it.
    remaining_attempts: int | None
    expires_at: datetime
    why_category: WhyCategory
    #: Why the factor switched inside the challenge (design CHL-05), if it did.
    switch_reason: SwitchReason | None = None
    #: Demo mode only: the code the orchestrator's OTP simulator accepts. Never in production.
    demo_otp_code: str | None = None
    #: OTP factors only: where the code goes, masked (``(11) •••••-0001``), for the design's
    #: "Por SMS para ..." line. Set on the challenge views (read, dispatch, attempt).
    masked_phone: str | None = None


class OperationOut(BaseModel):
    operation_id: UUID
    kind: str
    #: ``awaiting_challenge``, ``completed``, ``denied`` or ``in_review``.
    status: str
    amount_brl: Money
    created_at: datetime
    review_deadline: datetime | None = None
    #: ``released``, ``denied``, ``expired`` or ``insufficient_funds`` when it applies.
    result: str | None = None
    details: dict[str, Any]


class ActionResult(BaseModel):
    status: Status
    why_category: WhyCategory | None = None
    challenge: ChallengeOut | None = None
    #: For an action without a session (onboarding, login): the bearer for its challenge.
    flow_token: str | None = None
    session: SessionOut | None = None
    operation: OperationOut | None = None


def demo_code(ctx: BankContext, factor: str) -> str | None:
    return ctx.settings.demo_otp_code if ctx.settings.demo and factor in OTP_FACTORS else None


def challenge_from_decision(ctx: BankContext, decision: Decision, why: WhyCategory) -> ChallengeOut:
    if decision.challenge_id is None or decision.challenge_expires_at is None:
        msg = "a step_up decision always has a challenge"
        raise ValueError(msg)
    factor = decision.selected_factor or ""
    return ChallengeOut(
        challenge_id=decision.challenge_id,
        factor=factor,
        status="pending",
        dispatched=False,
        remaining_attempts=None,
        expires_at=decision.challenge_expires_at,
        why_category=why,
        demo_otp_code=demo_code(ctx, factor),
    )


def challenge_from_view(
    ctx: BankContext, view: ChallengeView, why: WhyCategory, phone: str | None = None
) -> ChallengeOut:
    otp = view.active_factor in OTP_FACTORS
    return ChallengeOut(
        challenge_id=view.challenge_id,
        factor=view.active_factor,
        status=view.status,
        dispatched=view.dispatched,
        remaining_attempts=view.remaining_attempts,
        expires_at=view.expires_at,
        why_category=why,
        switch_reason=switch_reason(view.reason_codes),
        demo_otp_code=demo_code(ctx, view.active_factor),
        masked_phone=mask_phone(phone) if otp and phone else None,
    )


def operation_out(operation: Operation) -> OperationOut:
    return OperationOut(
        operation_id=operation.operation_id,
        kind=operation.kind.value,
        status=operation.status.value,
        amount_brl=operation.amount_brl,
        created_at=operation.created_at,
        review_deadline=operation.review_deadline,
        result=operation.result,
        details=operation.details,
    )


def dump(result: ActionResult) -> dict[str, Any]:
    return result.model_dump(mode="json")
