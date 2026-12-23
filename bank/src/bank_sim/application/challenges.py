"""Challenge relay (ADR-0052 §1): the app answers the factor through the bank, which
forwards to the orchestrator's ``/v1/challenges`` and, on a pass, finishes the pending action.

Who may relay: the session of the action's customer (Pix, credit), or the flow token the
action answered (onboarding, binding, login), stored as its SHA-256. A failed or expired
challenge ends with the orchestrator's fail-safe outcome (``final_outcome``): deny, or
review (credit, and the onboarding selfie of ADR-0031). Nothing is opened, bound, booked or
contracted on a review: the bank acts only on an ``allow`` or a passed challenge.
"""

from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from bank_sim.application.access import (
    complete_binding,
    complete_login,
    complete_onboarding,
    record_login,
)
from bank_sim.application.core import (
    BankContext,
    BankError,
    Call,
    SessionOut,
    authenticate,
    unavailable,
)
from bank_sim.application.money import complete_operation, stop_operation
from bank_sim.application.outcomes import (
    OTP_FACTORS,
    ActionResult,
    ChallengeOut,
    Status,
    challenge_from_view,
    dump,
    operation_out,
)
from bank_sim.domain.ids import same_digest, sha256_hex
from bank_sim.domain.models import (
    LoginResult,
    Operation,
    OperationStatus,
    Pending,
    PendingKind,
    PendingStatus,
)
from bank_sim.ports.orchestrator import (
    ChallengeView,
    OrchestratorRejectedError,
    OrchestratorUnavailableError,
)

#: Codes of ``/v1/challenges`` the app may see (states of the challenge, no value inside).
_PASS_THROUGH = frozenset(
    {
        "CHALLENGE_NOT_FOUND",
        "CHALLENGE_CLOSED",
        "CHALLENGE_EXPIRED",
        "CHALLENGE_WRONG_FACTOR",
        "CHALLENGE_NOT_DISPATCHABLE",
        "CHALLENGE_NOT_DISPATCHED",
        "CHALLENGE_DISPATCH_LIMIT",
        "CHALLENGE_MAX_ATTEMPTS",
        "CHALLENGE_NO_FACTOR_AVAILABLE",
        "IDEMPOTENCY_REQUEST_IN_PROGRESS",
        "IDEMPOTENCY_KEY_REUSED",
    }
)
_SESSION_KINDS = frozenset({PendingKind.PIX, PendingKind.CREDIT})


class AttemptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    factor: Annotated[str, StringConstraints(min_length=1, max_length=32)]
    answer: Annotated[str, StringConstraints(min_length=1, max_length=256)] = Field(
        repr=False,
        description="OTP code, transactional password, or the capture reference of the face "
        "provider's SDK. Forwarded, never stored or logged.",
    )


async def authorize(ctx: BankContext, challenge_id: UUID, token: str | None) -> Pending:
    """The pending action of a challenge, if the bearer may relay it; ``404`` otherwise (an
    unknown challenge and another customer's look the same)."""
    pending = await ctx.store.pending_by_challenge(challenge_id)
    missing = BankError(404, "CHALLENGE_NOT_FOUND", "no challenge with this id")
    if pending is None:
        raise missing
    if pending.kind in _SESSION_KINDS:
        auth = await authenticate(ctx, token)
        if auth.customer.customer_no != pending.customer_no:
            raise missing
        return pending
    if not token or pending.flow_token_sha256 is None:
        raise BankError(401, "UNAUTHENTICATED", "the flow token of this action is required")
    if not same_digest(pending.flow_token_sha256, sha256_hex(token)):
        raise missing
    return pending


async def _phone_of(ctx: BankContext, pending: Pending) -> str | None:
    """The registered phone the code goes to: the customer's, or the onboarding identity's."""
    if pending.customer_no is not None:
        customer = await ctx.store.customer(pending.customer_no)
        return customer.phone if customer is not None else None
    if pending.identity_id is not None:
        identity = await ctx.store.identity(pending.identity_id)
        return identity.phone if identity is not None else None
    return None  # pragma: no cover - every pending action has a customer or an identity


async def _out(ctx: BankContext, current: ChallengeView, pending: Pending) -> ChallengeOut:
    """The challenge as the app sees it; an OTP factor names the masked phone (design CHL-02)."""
    otp = current.active_factor in OTP_FACTORS
    phone = await _phone_of(ctx, pending) if otp else None
    return challenge_from_view(ctx, current, pending.why_category, phone)


def _relay_error(exc: OrchestratorRejectedError) -> BankError:
    if exc.code in _PASS_THROUGH:
        return BankError(exc.status, exc.code, "the challenge cannot take this request now")
    return unavailable()


async def view(ctx: BankContext, pending: Pending) -> ChallengeOut:
    try:
        current = await ctx.orchestrator.challenge(pending.challenge_id)
    except OrchestratorUnavailableError:
        raise unavailable() from None
    except OrchestratorRejectedError as exc:
        raise _relay_error(exc) from None
    return await _out(ctx, current, pending)


async def dispatch(ctx: BankContext, call: Call, pending: Pending) -> dict[str, Any]:
    try:
        current = await ctx.orchestrator.dispatch(pending.challenge_id, call.key)
    except OrchestratorUnavailableError:
        raise unavailable() from None
    except OrchestratorRejectedError as exc:
        raise _relay_error(exc) from None
    challenge = await _out(ctx, current, pending)
    return dump(
        ActionResult(
            status=Status.CHALLENGE_REQUIRED, why_category=pending.why_category, challenge=challenge
        )
    )


async def attempt(
    ctx: BankContext, call: Call, pending: Pending, req: AttemptRequest
) -> dict[str, Any]:
    try:
        current = await ctx.orchestrator.attempt(
            pending.challenge_id, req.factor, req.answer, call.key
        )
    except OrchestratorUnavailableError:
        raise unavailable() from None
    except OrchestratorRejectedError as exc:
        raise _relay_error(exc) from None
    challenge = await _out(ctx, current, pending)
    if current.status == "pending":
        return dump(
            ActionResult(
                status=Status.CHALLENGE_REQUIRED,
                why_category=pending.why_category,
                challenge=challenge,
            )
        )
    if current.status == "passed":
        return dump(await _finish(ctx, call, pending, current, challenge))
    return dump(await _stop(ctx, pending, current, challenge))


async def _customer(ctx: BankContext, pending: Pending) -> Any:
    customer = await ctx.store.customer(pending.customer_no or 0)
    if customer is None:  # pragma: no cover - a login or binding pending has its customer
        raise BankError(404, "CHALLENGE_NOT_FOUND", "no challenge with this id")
    return customer


async def _finish(
    ctx: BankContext, call: Call, pending: Pending, current: ChallengeView, challenge: ChallengeOut
) -> ActionResult:
    session: SessionOut | None = None
    operation: Operation | None = None
    if pending.kind is PendingKind.ONBOARDING:
        identity = await ctx.store.identity(pending.identity_id or "")
        if identity is None or pending.install_id is None or pending.credential_hmac is None:
            raise BankError(409, "CHALLENGE_CLOSED", "the action can no longer be finished")
        session = await complete_onboarding(
            ctx, call, identity, pending.install_id, pending.credential_hmac
        )
    elif pending.kind is PendingKind.BIND:
        customer = await _customer(ctx, pending)
        if pending.install_id is None or pending.credential_hmac is None:  # pragma: no cover
            raise BankError(409, "CHALLENGE_CLOSED", "the action can no longer be finished")
        session = await complete_binding(
            ctx,
            call,
            customer,
            pending.install_id,
            pending.credential_hmac,
            pending.replace_binding_id,
        )
        await record_login(
            ctx,
            customer.customer_no,
            LoginResult.CONFIRMED,
            binding_id=None,
            factor=current.active_factor,
        )
    elif pending.kind is PendingKind.LOGIN:
        customer = await _customer(ctx, pending)
        if pending.binding_id is None:  # pragma: no cover - a login pending has its binding
            raise BankError(409, "CHALLENGE_CLOSED", "the action can no longer be finished")
        binding = await ctx.store.binding(pending.binding_id)
        if binding is None or binding.unbound_at is not None:
            raise BankError(409, "INSTALL_NOT_BOUND", "this install is no longer bound")
        session = await complete_login(ctx, call, customer, pending.binding_id)
        await record_login(
            ctx,
            customer.customer_no,
            LoginResult.CONFIRMED,
            binding_id=pending.binding_id,
            factor=current.active_factor,
        )
    elif pending.operation_id is not None:
        operation = await complete_operation(ctx, pending.operation_id)
    await ctx.store.finish_pending(pending.pending_id, PendingStatus.COMPLETED)
    if operation is not None and operation.status is OperationStatus.DENIED:
        return ActionResult(
            status=Status.DENIED, challenge=challenge, operation=operation_out(operation)
        )
    return ActionResult(
        status=Status.COMPLETED,
        challenge=challenge,
        session=session,
        operation=operation_out(operation) if operation is not None else None,
    )


async def _stop(
    ctx: BankContext, pending: Pending, current: ChallengeView, challenge: ChallengeOut
) -> ActionResult:
    """Failed or expired: the orchestrator's fail-safe outcome. A Pix is never held here:
    only a decision's own review reserves money, so a Pix that failed its challenge is
    denied (the conservative reading of design PIX-24 C)."""
    review = current.final_outcome == "manual_review" and pending.kind is not PendingKind.PIX
    status = PendingStatus.IN_REVIEW if review else PendingStatus.FAILED
    operation: Operation | None = None
    if pending.operation_id is not None:
        operation = await stop_operation(ctx, pending.operation_id, review=review)
    first = await ctx.store.finish_pending(pending.pending_id, status)
    if first and pending.kind in (PendingKind.LOGIN, PendingKind.BIND):
        await record_login(
            ctx, pending.customer_no or 0, LoginResult.BLOCKED, binding_id=pending.binding_id
        )
    return ActionResult(
        status=Status.IN_REVIEW if review else Status.DENIED,
        why_category=pending.why_category,
        challenge=challenge,
        operation=operation_out(operation) if operation is not None else None,
    )
