"""Onboarding, login on a bound install, binding a new install, password and logout.

- Opening an account and binding its first install is one ``profile_change`` decision
  (ADR-0052 §1, q18); binding a new install is one too (q2), after the bank checks the
  password (design Q-A9: one face check, not two).
- The bank binds an install only after an ``allow`` or a passed challenge, keeps the device
  secret's SHA-256 only, and never opens a session on an unbound install.
- Orchestrator unreachable: ``503 ORCHESTRATOR_UNAVAILABLE`` (q1). Never fail open.
"""

import base64
import binascii
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from bank_sim.application.core import (
    BankContext,
    BankError,
    Call,
    SessionOut,
    decide,
    flow_token,
    issue_session,
    log_event,
    rejected,
    unavailable,
)
from bank_sim.application.outcomes import (
    STATUS_OF,
    ActionResult,
    Status,
    challenge_from_decision,
    dump,
)
from bank_sim.domain.app_signals import AppSignals
from bank_sim.domain.cpf import mask_cpf
from bank_sim.domain.ids import same_digest, sha256_hex
from bank_sim.domain.models import (
    Binding,
    Customer,
    Identity,
    LedgerEntry,
    LedgerKind,
    LoginRecord,
    LoginResult,
    Pending,
    PendingKind,
)
from bank_sim.domain.passwords import WeakPasswordError, check_new_password
from bank_sim.domain.regions import region_for
from bank_sim.domain.synthetic import SYNTHETIC_CPFS, account_number
from bank_sim.domain.why import WhyCategory, why_category
from bank_sim.ports.orchestrator import (
    Decision,
    OrchestratorRejectedError,
    OrchestratorUnavailableError,
)
from bank_sim.ports.store import ConflictError

_STRICT = ConfigDict(extra="forbid")

#: 32 random bytes, base64url without padding (43 characters).
DeviceSecret = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{43}$")]
#: Hex SHA-256 of those 32 bytes, sent at login instead of the secret (it leaves the phone
#: once, at binding; ADR-0052 §2).
SecretDigest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Password = Annotated[str, StringConstraints(min_length=1, max_length=64)]
Handle = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]


def secret_digest(secret: str) -> str:
    try:
        raw = base64.urlsafe_b64decode(secret + "=")
    except (binascii.Error, ValueError):  # pragma: no cover - the pattern already checks it
        raise BankError(422, "INVALID_REQUEST", "device_secret is not base64url") from None
    if len(raw) != 32:  # pragma: no cover - 43 base64url characters are 32 bytes
        raise BankError(422, "INVALID_REQUEST", "device_secret must be 32 bytes")
    return sha256_hex(raw)


# --- Reads -------------------------------------------------------------------------------


class IdentityOut(BaseModel):
    identity_id: str
    name: str
    masked_cpf: str
    masked_phone: str
    email: str
    city: str
    has_account: bool


class CustomerCard(BaseModel):
    """A customer with an account, for "login on a new phone" (design LOG-10)."""

    handle: str
    first_name: str
    masked_cpf: str


def _mask_phone(phone: str) -> str:
    return f"{phone[:5]}•••••{phone[-4:]}"


async def identities(ctx: BankContext) -> list[IdentityOut]:
    found = []
    for identity in await ctx.store.identities():
        account = await ctx.store.customer(identity.customer_no)
        found.append(
            IdentityOut(
                identity_id=identity.identity_id,
                name=identity.name,
                masked_cpf=mask_cpf(identity.cpf),
                masked_phone=_mask_phone(identity.phone),
                email=identity.email,
                city=identity.city,
                has_account=account is not None,
            )
        )
    return found


async def customer_cards(ctx: BankContext) -> list[CustomerCard]:
    return [
        CustomerCard(handle=c.handle, first_name=c.first_name, masked_cpf=mask_cpf(c.cpf))
        for c in await ctx.store.customers()
    ]


# --- Shared steps ------------------------------------------------------------------------


async def _check_password(ctx: BankContext, handle: str, password: str) -> Customer:
    """The customer behind a handle and password, or ``401``/``423``.

    The attempt is counted before the (slow) argon2 check, atomically, so concurrent guesses
    cannot all get a verdict (QA 5.3 M4); a correct password resets the count.
    """
    customer = await ctx.store.customer_by_handle(handle)
    now = ctx.clock()
    if customer is None:
        raise BankError(401, "INVALID_CREDENTIALS", "handle or password is wrong")
    limit = ctx.settings.password_lock_after
    attempt = await ctx.store.reserve_login_attempt(
        customer.customer_no,
        now=now,
        lock_after=limit,
        locked_until=now + timedelta(minutes=ctx.settings.password_lock_minutes),
    )
    if attempt is None:
        raise BankError(423, "PASSWORD_LOCKED", "too many wrong passwords; try again later")
    if not ctx.password_ok(customer.password_hash, password):
        left = max(limit - attempt, 0)
        if left == 0:
            raise BankError(423, "PASSWORD_LOCKED", "too many wrong passwords; try again later")
        raise BankError(
            401,
            "INVALID_CREDENTIALS",
            "handle or password is wrong",
            {"remaining_attempts": left},
        )
    await ctx.store.reset_login_failures(customer.customer_no)
    return customer


async def _decide_or_fail(
    ctx: BankContext,
    call: Call,
    *,
    use_case: str,
    customer_no: int,
    cpf: str,
    install_id: UUID,
    signals: AppSignals | None,
) -> Decision:
    try:
        return await decide(
            ctx,
            call,
            use_case=use_case,
            customer_no=customer_no,
            cpf=cpf,
            install_id=install_id,
            signals=signals,
        )
    except OrchestratorUnavailableError:
        raise unavailable() from None
    except OrchestratorRejectedError as exc:
        raise rejected(exc) from None


def _region(signals: AppSignals | None) -> str | None:
    geo = signals.geo if signals is not None else None
    return region_for(geo.geohash if geo is not None else None)


async def record_login(
    ctx: BankContext,
    customer_no: int,
    result: LoginResult,
    *,
    binding_id: UUID | None,
    factor: str | None = None,
    region: str | None = None,
) -> None:
    await ctx.store.add_login_record(
        LoginRecord(
            record_id=ctx.id_factory(),
            customer_no=customer_no,
            occurred_at=ctx.clock(),
            result=result,
            binding_id=binding_id,
            factor=factor,
            region=region,
        )
    )


async def _pending(
    ctx: BankContext,
    call: Call,
    decision: Decision,
    kind: PendingKind,
    why: WhyCategory,
    signals: AppSignals | None,
    **fields: Any,
) -> dict[str, Any]:
    """A step-up: keep what finishing the action needs, answer the challenge and its token."""
    challenge = challenge_from_decision(ctx, decision, why)
    token = flow_token(ctx, call)
    await ctx.store.create_pending(
        Pending(
            pending_id=ctx.id_factory(),
            kind=kind,
            event_id=decision.event_id,
            challenge_id=challenge.challenge_id,
            why_category=why,
            created_at=ctx.clock(),
            expires_at=challenge.expires_at,
            flow_token_sha256=sha256_hex(token),
            scenario=signals.scenario.value if signals and signals.scenario else None,
            **fields,
        )
    )
    return dump(
        ActionResult(
            status=Status.CHALLENGE_REQUIRED,
            why_category=why,
            challenge=challenge,
            flow_token=token,
        )
    )


def _stopped(decision: Decision, why: WhyCategory) -> dict[str, Any]:
    return dump(ActionResult(status=STATUS_OF[decision.outcome], why_category=why))


# --- Completing actions (also called by the challenge relay) -----------------------------


def _customer_from(identity: Identity, now: datetime) -> Customer:
    if identity.cpf not in SYNTHETIC_CPFS:
        raise BankError(422, "CPF_NOT_SYNTHETIC", "only the bank's synthetic identities")
    return Customer(
        customer_no=identity.customer_no,
        handle=identity.email.split("@", 1)[0],
        name=identity.name,
        cpf=identity.cpf,
        phone=identity.phone,
        email=identity.email,
        account_number=account_number(identity.customer_no),
        password_hash=None,
        credit_limit_brl=Decimal("5000.00"),
        identity_id=identity.identity_id,
        created_at=now,
    )


async def complete_onboarding(
    ctx: BankContext, call: Call, identity: Identity, install_id: UUID, credential_hmac: str
) -> SessionOut:
    now = ctx.clock()
    customer = _customer_from(identity, now)
    binding = Binding(
        binding_id=ctx.id_factory(),
        customer_no=customer.customer_no,
        install_id=install_id,
        credential_hmac=credential_hmac,
        bound_at=now,
        last_seen_at=now,
    )
    opening = LedgerEntry(
        entry_id=ctx.id_factory(),
        customer_no=customer.customer_no,
        kind=LedgerKind.OPENING_CREDIT,
        amount_brl=ctx.settings.opening_balance_brl,
        created_at=now,
    )
    session, out = await issue_session(ctx, call, customer, binding.binding_id)
    try:
        await ctx.store.open_account(customer, opening, binding, session)
    except ConflictError:
        raise BankError(
            409, "IDENTITY_HAS_ACCOUNT", "this identity already has an account"
        ) from None
    return out


async def complete_binding(
    ctx: BankContext,
    call: Call,
    customer: Customer,
    install_id: UUID,
    credential_hmac: str,
    replace: UUID | None,
) -> SessionOut:
    now = ctx.clock()
    binding = Binding(
        binding_id=ctx.id_factory(),
        customer_no=customer.customer_no,
        install_id=install_id,
        credential_hmac=credential_hmac,
        bound_at=now,
        last_seen_at=now,
    )
    session, out = await issue_session(ctx, call, customer, binding.binding_id)
    try:
        await ctx.store.bind(binding, session, replace, max_active=ctx.settings.max_bound_installs)
    except ConflictError:
        raise BankError(
            409, "BINDING_CONFLICT", "the bound installs changed; start again"
        ) from None
    return out


async def complete_login(
    ctx: BankContext, call: Call, customer: Customer, binding_id: UUID
) -> SessionOut:
    session, out = await issue_session(ctx, call, customer, binding_id)
    await ctx.store.create_session(session)
    return out


# --- Onboarding --------------------------------------------------------------------------


class OpenAccountRequest(BaseModel):
    """No CPF or name is typed: the person picks one of the bank's SYNTHETIC identities."""

    model_config = _STRICT

    identity_id: Annotated[str, StringConstraints(min_length=1, max_length=32)]
    install_id: UUID
    device_secret: DeviceSecret
    app_signals: AppSignals | None = None


async def open_account(ctx: BankContext, call: Call, req: OpenAccountRequest) -> dict[str, Any]:
    identity = await ctx.store.identity(req.identity_id)
    if identity is None:
        raise BankError(404, "IDENTITY_NOT_FOUND", "no synthetic identity with this id")
    if identity.cpf not in SYNTHETIC_CPFS:
        raise BankError(422, "CPF_NOT_SYNTHETIC", "only the bank's synthetic identities")
    if await ctx.store.customer(identity.customer_no) is not None:
        raise BankError(409, "IDENTITY_HAS_ACCOUNT", "this identity already has an account")
    ctx.check_signals(req.app_signals)
    secret = ctx.credential_verifier(secret_digest(req.device_secret))
    decision = await _decide_or_fail(
        ctx,
        call,
        use_case="profile_change",
        customer_no=identity.customer_no,
        cpf=identity.cpf,
        install_id=req.install_id,
        signals=req.app_signals,
    )
    why = why_category(decision.reason_codes)
    await log_event(
        ctx,
        decision.event_id,
        use_case="profile_change",
        outcome=decision.outcome,
        customer_no=identity.customer_no,
        signals=req.app_signals,
        why=None if decision.outcome == "allow" else why,
    )
    if decision.outcome == "allow":
        session = await complete_onboarding(ctx, call, identity, req.install_id, secret)
        return dump(ActionResult(status=Status.COMPLETED, session=session))
    if decision.outcome == "step_up":
        return await _pending(
            ctx,
            call,
            decision,
            PendingKind.ONBOARDING,
            why,
            req.app_signals,
            identity_id=identity.identity_id,
            install_id=req.install_id,
            credential_hmac=secret,
        )
    return _stopped(decision, why)


# --- Login on a bound install ------------------------------------------------------------


class LoginRequest(BaseModel):
    model_config = _STRICT

    handle: Handle
    password: Password = Field(repr=False)
    install_id: UUID
    device_secret_sha256: SecretDigest = Field(repr=False)
    app_signals: AppSignals | None = None


async def login(ctx: BankContext, call: Call, req: LoginRequest) -> dict[str, Any]:
    customer = await _check_password(ctx, req.handle, req.password)
    binding = next(
        (
            b
            for b in await ctx.store.bindings(customer.customer_no)
            if b.install_id == req.install_id and b.unbound_at is None
        ),
        None,
    )
    if binding is None:
        raise BankError(409, "INSTALL_NOT_BOUND", "this install is not bound: bind it first")
    if not same_digest(binding.credential_hmac, ctx.credential_verifier(req.device_secret_sha256)):
        raise BankError(401, "INVALID_DEVICE_CREDENTIAL", "the device credential is wrong")
    ctx.check_signals(req.app_signals)
    decision = await _decide_or_fail(
        ctx,
        call,
        use_case="login",
        customer_no=customer.customer_no,
        cpf=customer.cpf,
        install_id=req.install_id,
        signals=req.app_signals,
    )
    why = why_category(decision.reason_codes)
    region = _region(req.app_signals)
    await log_event(
        ctx,
        decision.event_id,
        use_case="login",
        outcome=decision.outcome,
        customer_no=customer.customer_no,
        signals=req.app_signals,
        why=None if decision.outcome == "allow" else why,
    )
    if decision.outcome == "allow":
        await record_login(
            ctx, customer.customer_no, LoginResult.OK, binding_id=binding.binding_id, region=region
        )
        session = await complete_login(ctx, call, customer, binding.binding_id)
        return dump(ActionResult(status=Status.COMPLETED, session=session))
    if decision.outcome == "step_up":
        return await _pending(
            ctx,
            call,
            decision,
            PendingKind.LOGIN,
            why,
            req.app_signals,
            customer_no=customer.customer_no,
            binding_id=binding.binding_id,
        )
    await record_login(
        ctx, customer.customer_no, LoginResult.BLOCKED, binding_id=binding.binding_id, region=region
    )
    return _stopped(decision, why)


# --- Binding a new install ---------------------------------------------------------------


class BindRequest(BaseModel):
    model_config = _STRICT

    handle: Handle
    password: Password = Field(repr=False)
    install_id: UUID
    device_secret: DeviceSecret = Field(repr=False)
    #: With 2 installs bound already: the one this install replaces (design LOG-13).
    replace_binding_id: UUID | None = None
    app_signals: AppSignals | None = None


class BoundDevice(BaseModel):
    binding_id: UUID
    bound_at: datetime
    last_seen_at: datetime


async def bind_install(ctx: BankContext, call: Call, req: BindRequest) -> dict[str, Any]:
    customer = await _check_password(ctx, req.handle, req.password)
    active = [b for b in await ctx.store.bindings(customer.customer_no) if b.unbound_at is None]
    if any(b.install_id == req.install_id for b in active):
        raise BankError(409, "INSTALL_ALREADY_BOUND", "this install is bound: log in instead")
    replace = req.replace_binding_id
    if replace is not None and all(b.binding_id != replace for b in active):
        raise BankError(404, "BINDING_NOT_FOUND", "no bound install with this id")
    if len(active) >= ctx.settings.max_bound_installs and replace is None:
        devices = [
            BoundDevice(binding_id=b.binding_id, bound_at=b.bound_at, last_seen_at=b.last_seen_at)
            for b in active
        ]
        raise BankError(
            409,
            "BINDING_LIMIT_REACHED",
            "the customer has the most bound installs: choose one to replace",
            {"bound_devices": [d.model_dump(mode="json") for d in devices]},
        )
    ctx.check_signals(req.app_signals)
    secret = ctx.credential_verifier(secret_digest(req.device_secret))
    decision = await _decide_or_fail(
        ctx,
        call,
        use_case="profile_change",
        customer_no=customer.customer_no,
        cpf=customer.cpf,
        install_id=req.install_id,
        signals=req.app_signals,
    )
    why = why_category(decision.reason_codes, binding=True)
    await log_event(
        ctx,
        decision.event_id,
        use_case="profile_change",
        outcome=decision.outcome,
        customer_no=customer.customer_no,
        signals=req.app_signals,
        why=None if decision.outcome == "allow" else why,
    )
    if decision.outcome == "allow":
        session = await complete_binding(ctx, call, customer, req.install_id, secret, replace)
        await record_login(
            ctx,
            customer.customer_no,
            LoginResult.OK,
            binding_id=None,
            region=_region(req.app_signals),
        )
        return dump(ActionResult(status=Status.COMPLETED, session=session))
    if decision.outcome == "step_up":
        return await _pending(
            ctx,
            call,
            decision,
            PendingKind.BIND,
            why,
            req.app_signals,
            customer_no=customer.customer_no,
            install_id=req.install_id,
            credential_hmac=secret,
            replace_binding_id=replace,
        )
    await record_login(
        ctx,
        customer.customer_no,
        LoginResult.BLOCKED,
        binding_id=None,
        region=_region(req.app_signals),
    )
    return _stopped(decision, why)


# --- Password and logout -----------------------------------------------------------------


class SetPasswordRequest(BaseModel):
    model_config = _STRICT

    password: Password = Field(repr=False)


async def set_password(
    ctx: BankContext, customer: Customer, req: SetPasswordRequest
) -> dict[str, Any]:
    """The first password after onboarding (design ONB-09). Changing it later is a
    ``profile_change`` with face (design Q-S1), not built in this step."""
    if customer.password_hash is not None:
        raise BankError(409, "PASSWORD_ALREADY_SET", "the password is already set")
    try:
        check_new_password(req.password)
    except WeakPasswordError as exc:
        raise BankError(422, "WEAK_PASSWORD", str(exc)) from None
    if not await ctx.store.set_password(customer.customer_no, ctx.hash_password(req.password)):
        raise BankError(409, "PASSWORD_ALREADY_SET", "the password is already set")
    return {"password_set": True}
