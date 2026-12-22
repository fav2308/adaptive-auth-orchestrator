"""Pix and credit: decided by the orchestrator, booked in the append-only ledger.

The balance and the ledger change only on an ``allow`` or a passed challenge (ADR-0052,
step 5.3), and a Pix held for review reserves its amount (design Q-P2) until the review
ends. If the orchestrator cannot be reached, a Pix is denied and nothing is contracted,
never queued and never allowed (§5, q1).
"""

from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints

from bank_sim.application.core import (
    Authenticated,
    BankContext,
    BankError,
    Call,
    decide,
    log_event,
    rejected,
)
from bank_sim.application.outcomes import (
    STATUS_OF,
    ActionResult,
    Status,
    challenge_from_decision,
    dump,
    operation_out,
)
from bank_sim.domain.app_signals import AppSignals
from bank_sim.domain.credit import (
    INSTALLMENT_CHOICES,
    MIN_AMOUNT,
    CreditOutOfRangeError,
    Simulation,
    simulate,
)
from bank_sim.domain.models import (
    LedgerEntry,
    LedgerKind,
    Operation,
    OperationKind,
    OperationStatus,
    Pending,
    PendingKind,
)
from bank_sim.domain.money import Amount, Money
from bank_sim.domain.pix import (
    InvalidPixKeyError,
    PeriodLimit,
    PixLimitExceededError,
    PixLimits,
    Recipient,
    check_limits,
    local_midnight,
    recipient_for,
)
from bank_sim.domain.why import WhyCategory, why_category
from bank_sim.ports.orchestrator import (
    Decision,
    OrchestratorRejectedError,
    OrchestratorUnavailableError,
)
from bank_sim.ports.store import InsufficientFundsError

_STRICT = ConfigDict(extra="forbid")
PixKey = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=77)]
#: Codes the app may see as a client error; every other refusal is a deny (fail closed).
_CLIENT_ERRORS = frozenset(
    {
        "INVALID_APP_SIGNALS",
        "CONFLICTING_CONTEXT",
        "IDEMPOTENCY_REQUEST_IN_PROGRESS",
        "IDEMPOTENCY_KEY_REUSED",
    }
)


def pix_limits(ctx: BankContext) -> PixLimits:
    s = ctx.settings
    return PixLimits(
        day=PeriodLimit(per_pix_brl=s.pix_day_per_pix_brl, per_day_brl=s.pix_day_per_day_brl),
        night=PeriodLimit(per_pix_brl=s.pix_night_per_pix_brl, per_day_brl=s.pix_night_per_day_brl),
    )


def _entry(
    ctx: BankContext, customer_no: int, kind: LedgerKind, amount: Decimal, op: UUID
) -> LedgerEntry:
    return LedgerEntry(
        entry_id=ctx.id_factory(),
        customer_no=customer_no,
        kind=kind,
        amount_brl=amount,
        created_at=ctx.clock(),
        operation_id=op,
    )


async def _install_of(ctx: BankContext, auth: Authenticated) -> UUID:
    binding = await ctx.store.binding(auth.session.binding_id)
    if binding is None:  # pragma: no cover - authenticate() checked the binding
        raise BankError(401, "UNAUTHENTICATED", "this install is no longer bound")
    return binding.install_id


async def _decision_or_none(
    ctx: BankContext,
    call: Call,
    auth: Authenticated,
    use_case: str,
    amount: Decimal,
    signals: AppSignals | None,
) -> Decision | None:
    """The decision, or ``None`` when none could be had (the caller denies)."""
    try:
        return await decide(
            ctx,
            call,
            use_case=use_case,
            customer_no=auth.customer.customer_no,
            cpf=auth.customer.cpf,
            install_id=await _install_of(ctx, auth),
            signals=signals,
            value=amount,
        )
    except OrchestratorUnavailableError:
        return None
    except OrchestratorRejectedError as exc:
        if exc.code in _CLIENT_ERRORS:
            raise rejected(exc) from None
        return None


async def _book(
    ctx: BankContext,
    call: Call,
    auth: Authenticated,
    kind: OperationKind,
    amount: Decimal,
    details: dict[str, Any],
    decision: Decision | None,
    signals: AppSignals | None,
) -> dict[str, Any]:
    """Record the operation the decision allows, and answer the app."""
    customer_no = auth.customer.customer_no
    now = ctx.clock()
    op_id = ctx.id_factory()
    outcome = decision.outcome if decision is not None else "deny"
    why = (
        why_category(decision.reason_codes) if decision is not None else WhyCategory.PROTECTION_MODE
    )
    shown_why = None if outcome == "allow" else why
    is_pix = kind is OperationKind.PIX
    status, entries, require_funds = OperationStatus.DENIED, [], False
    deadline = decision.review_deadline if decision is not None else None
    if outcome == "allow":
        status, require_funds = OperationStatus.COMPLETED, is_pix
        entry = LedgerKind.PIX_OUT if is_pix else LedgerKind.CREDIT_DISBURSEMENT
        entries = [_entry(ctx, customer_no, entry, -amount if is_pix else amount, op_id)]
    elif outcome == "step_up":
        status = OperationStatus.AWAITING_CHALLENGE
    elif outcome == "manual_review":
        status = OperationStatus.IN_REVIEW
        if is_pix:
            # Reserved from the balance while the review runs (design Q-P2).
            entries = [_entry(ctx, customer_no, LedgerKind.PIX_HOLD, -amount, op_id)]
            require_funds = True
    operation = Operation(
        operation_id=op_id,
        customer_no=customer_no,
        kind=kind,
        event_id=call.event_id,
        amount_brl=amount,
        details=details,
        status=status,
        created_at=now,
        updated_at=now,
        why_category=shown_why,
        review_deadline=deadline,
    )
    try:
        await ctx.store.create_operation(operation, entries, require_funds=require_funds)
    except InsufficientFundsError:
        operation = operation.model_copy(
            update={"status": OperationStatus.DENIED, "result": "insufficient_funds"}
        )
        await ctx.store.create_operation(operation, [], require_funds=False)
    await log_event(
        ctx,
        call.event_id,
        use_case="pix" if is_pix else "credit_request",
        outcome=outcome if decision is not None else "unavailable",
        customer_no=customer_no,
        signals=signals,
        amount=amount,
        why=shown_why,
        review_deadline=deadline,
    )
    result = ActionResult(
        status=STATUS_OF[outcome] if operation.result is None else Status.DENIED,
        why_category=shown_why,
        operation=operation_out(operation),
    )
    if decision is not None and outcome == "step_up":
        challenge = challenge_from_decision(ctx, decision, why)
        await ctx.store.create_pending(
            Pending(
                pending_id=ctx.id_factory(),
                kind=PendingKind.PIX if is_pix else PendingKind.CREDIT,
                event_id=decision.event_id,
                challenge_id=challenge.challenge_id,
                why_category=why,
                created_at=now,
                expires_at=challenge.expires_at,
                customer_no=customer_no,
                operation_id=op_id,
                scenario=signals.scenario.value if signals and signals.scenario else None,
            )
        )
        result.challenge = challenge
    return dump(result)


# --- Pix ---------------------------------------------------------------------------------


class KeyLookupRequest(BaseModel):
    model_config = _STRICT

    key: PixKey


def lookup_key(req: KeyLookupRequest) -> Recipient:
    try:
        return recipient_for(req.key)
    except InvalidPixKeyError as exc:
        raise BankError(422, "INVALID_PIX_KEY", str(exc)) from None


class PixRequest(BaseModel):
    model_config = _STRICT

    key: PixKey
    amount_brl: Amount
    app_signals: AppSignals | None = None


async def send_pix(
    ctx: BankContext, call: Call, auth: Authenticated, req: PixRequest
) -> dict[str, Any]:
    recipient = lookup_key(KeyLookupRequest(key=req.key))
    customer_no = auth.customer.customer_no
    amount = req.amount_brl
    if amount > await ctx.store.balance(customer_no):
        raise BankError(422, "INSUFFICIENT_FUNDS", "the amount is above the available balance")
    spent = await ctx.store.pix_out_since(customer_no, local_midnight(call.started_at))
    try:
        check_limits(pix_limits(ctx), amount, spent, call.started_at)
    except PixLimitExceededError as exc:
        raise BankError(422, "PIX_LIMIT_EXCEEDED", str(exc)) from None
    ctx.check_signals(req.app_signals)
    decision = await _decision_or_none(ctx, call, auth, "pix", amount, req.app_signals)
    details = {
        "recipient_name": recipient.name,
        "recipient_key_type": recipient.key_type.value,
        "recipient_masked_key": recipient.masked_key,
        "recipient_bank": recipient.bank,
    }
    return await _book(
        ctx, call, auth, OperationKind.PIX, amount, details, decision, req.app_signals
    )


# --- Credit ------------------------------------------------------------------------------


class CreditOffer(BaseModel):
    limit_brl: Money
    min_amount_brl: Money
    monthly_rate_pct: Money
    installment_choices: list[int]


def credit_offer(ctx: BankContext, auth: Authenticated) -> CreditOffer:
    return CreditOffer(
        limit_brl=auth.customer.credit_limit_brl,
        min_amount_brl=MIN_AMOUNT,
        monthly_rate_pct=ctx.settings.credit_monthly_rate * 100,
        installment_choices=list(INSTALLMENT_CHOICES),
    )


class SimulationRequest(BaseModel):
    model_config = _STRICT

    amount_brl: Amount
    installments: int


def simulate_credit(ctx: BankContext, auth: Authenticated, req: SimulationRequest) -> Simulation:
    try:
        return simulate(
            req.amount_brl,
            req.installments,
            monthly_rate=ctx.settings.credit_monthly_rate,
            limit=auth.customer.credit_limit_brl,
            today=ctx.clock().date(),
        )
    except CreditOutOfRangeError as exc:
        raise BankError(422, "CREDIT_OUT_OF_RANGE", str(exc)) from None


class CreditRequest(SimulationRequest):
    app_signals: AppSignals | None = None


async def request_credit(
    ctx: BankContext, call: Call, auth: Authenticated, req: CreditRequest
) -> dict[str, Any]:
    sim = simulate_credit(ctx, auth, req)
    ctx.check_signals(req.app_signals)
    decision = await _decision_or_none(
        ctx, call, auth, "credit_request", req.amount_brl, req.app_signals
    )
    details = {
        "installments": sim.installments,
        "installment_brl": f"{sim.installment_brl}",
        "total_brl": f"{sim.total_brl}",
        "first_due_date": sim.first_due_date.isoformat(),
    }
    return await _book(
        ctx, call, auth, OperationKind.CREDIT, req.amount_brl, details, decision, req.app_signals
    )


# --- Finishing (challenge relay) and reviews ---------------------------------------------


async def complete_operation(ctx: BankContext, operation_id: UUID) -> Operation | None:
    """A passed challenge: book the Pix (if the balance still covers it) or the loan."""
    op = await ctx.store.operation(operation_id)
    if op is None:  # pragma: no cover - a pending action always has its operation
        return None
    is_pix = op.kind is OperationKind.PIX
    kind = LedgerKind.PIX_OUT if is_pix else LedgerKind.CREDIT_DISBURSEMENT
    entry = _entry(
        ctx, op.customer_no, kind, -op.amount_brl if is_pix else op.amount_brl, op.operation_id
    )
    changes = {"status": OperationStatus.COMPLETED, "updated_at": ctx.clock()}
    try:
        done = await ctx.store.transition_operation(
            op.operation_id,
            OperationStatus.AWAITING_CHALLENGE,
            changes,
            [entry],
            require_funds=is_pix,
        )
    except InsufficientFundsError:
        changes = {
            "status": OperationStatus.DENIED,
            "result": "insufficient_funds",
            "updated_at": ctx.clock(),
        }
        done = await ctx.store.transition_operation(
            op.operation_id, OperationStatus.AWAITING_CHALLENGE, changes, [], require_funds=False
        )
    return done or await ctx.store.operation(operation_id)


async def stop_operation(ctx: BankContext, operation_id: UUID, *, review: bool) -> Operation | None:
    """A failed or expired challenge: denied, or in review for credit (the fail-safe)."""
    status = OperationStatus.IN_REVIEW if review else OperationStatus.DENIED
    changes = {"status": status, "updated_at": ctx.clock()}
    done = await ctx.store.transition_operation(
        operation_id, OperationStatus.AWAITING_CHALLENGE, changes, [], require_funds=False
    )
    return done or await ctx.store.operation(operation_id)


async def refresh_operation(ctx: BankContext, auth: Authenticated, operation_id: UUID) -> Operation:
    """The operation, its review status read from the orchestrator while in review."""
    op = await ctx.store.operation(operation_id)
    if op is None or op.customer_no != auth.customer.customer_no:
        raise BankError(404, "OPERATION_NOT_FOUND", "no operation with this id")
    if op.status is not OperationStatus.IN_REVIEW:
        return op
    try:
        review = await ctx.orchestrator.review(op.event_id)
    except (OrchestratorUnavailableError, OrchestratorRejectedError):
        return op  # the review goes on; the app shows the last known state
    if review is None or review.status == "pending":
        return op
    is_pix = op.kind is OperationKind.PIX
    now = ctx.clock()
    entries: list[LedgerEntry] = []
    if review.status == "released":
        status = OperationStatus.COMPLETED
        if is_pix:
            entries = [
                _entry(
                    ctx, op.customer_no, LedgerKind.PIX_HOLD_RELEASE, op.amount_brl, op.operation_id
                ),
                _entry(ctx, op.customer_no, LedgerKind.PIX_OUT, -op.amount_brl, op.operation_id),
            ]
        else:
            entries = [
                _entry(
                    ctx,
                    op.customer_no,
                    LedgerKind.CREDIT_DISBURSEMENT,
                    op.amount_brl,
                    op.operation_id,
                )
            ]
    else:
        status = OperationStatus.DENIED
        if is_pix:
            entries = [
                _entry(
                    ctx, op.customer_no, LedgerKind.PIX_HOLD_RELEASE, op.amount_brl, op.operation_id
                )
            ]
    changes: dict[str, Any] = {"status": status, "result": review.status, "updated_at": now}
    done = await ctx.store.transition_operation(
        op.operation_id, OperationStatus.IN_REVIEW, changes, entries, require_funds=False
    )
    return done or await ctx.store.operation(operation_id) or op
