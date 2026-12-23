"""Shared pieces of the use cases: errors, the context, idempotency, sessions, decisions."""

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from pydantic import BaseModel

from bank_sim.config import Settings
from bank_sim.domain.app_signals import AppSignals, InvalidAppSignalsError, check_app_signals
from bank_sim.domain.cpf import mask_cpf
from bank_sim.domain.ids import (
    credential_hmac,
    derive_token,
    device_id_for,
    event_id_for,
    request_fingerprint,
    sha256_hex,
    subject_id,
)
from bank_sim.domain.models import (
    Customer,
    EventLogEntry,
    IdempotencyState,
    Session,
)
from bank_sim.domain.why import WhyCategory
from bank_sim.ports.orchestrator import (
    Decision,
    DecisionRequest,
    Orchestrator,
    OrchestratorRejectedError,
)
from bank_sim.ports.store import BankStore

Clock = Callable[[], datetime]


def utc_now() -> datetime:
    return datetime.now(UTC)


class BankError(Exception):
    """An error answer: HTTP status, stable code, a message that never carries a value."""

    def __init__(
        self, status: int, code: str, message: str, extra: dict[str, Any] | None = None
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.extra = extra or {}


def unavailable() -> BankError:
    return BankError(
        503, "ORCHESTRATOR_UNAVAILABLE", "the bank could not get a security decision; try again"
    )


def invalid_signals(message: str) -> BankError:
    return BankError(422, "INVALID_APP_SIGNALS", message)


def rejected(exc: OrchestratorRejectedError) -> BankError:
    """A 4xx of the orchestrator, as the app may see it; anything unexpected fails closed."""
    if exc.code in ("INVALID_APP_SIGNALS", "CONFLICTING_CONTEXT"):
        return invalid_signals("app_signals were refused by the security check")
    if exc.code == "IDEMPOTENCY_REQUEST_IN_PROGRESS":
        return BankError(409, exc.code, "the same request is still running; retry shortly")
    if exc.code == "IDEMPOTENCY_KEY_REUSED":
        return BankError(422, exc.code, "this Idempotency-Key was used for another request")
    return unavailable()


def make_hasher(settings: Settings) -> PasswordHasher:
    """argon2id (argon2-cffi's default type) with the configured cost."""
    return PasswordHasher(
        time_cost=settings.argon2_time_cost, memory_cost=settings.argon2_memory_kib
    )


@dataclass
class BankContext:
    settings: Settings
    store: BankStore
    orchestrator: Orchestrator
    clock: Clock = utc_now
    id_factory: Callable[[], UUID] = uuid4
    hasher: PasswordHasher = field(init=False)

    def __post_init__(self) -> None:
        self.hasher = make_hasher(self.settings)

    @property
    def secret(self) -> bytes:
        return self.settings.server_secret.get_secret_value().encode()

    def device_id(self, install_id: UUID) -> str:
        return device_id_for(install_id, self.settings.device_key.get_secret_value().encode())

    def credential_verifier(self, login_digest: str) -> str:
        """The stored form of a device credential (see ``credential_hmac``)."""
        return credential_hmac(self.settings.device_key.get_secret_value().encode(), login_digest)

    def hash_password(self, password: str) -> str:
        return str(self.hasher.hash(password))

    def password_ok(self, stored: str | None, password: str) -> bool:
        if stored is None:
            return False
        try:
            return bool(self.hasher.verify(stored, password))
        except (VerificationError, InvalidHashError):
            return False

    def check_signals(self, signals: AppSignals | None, at: datetime | None = None) -> None:
        """Validate ``app_signals`` as of ``at`` (the call's event time, so a retry of the same
        key is judged as its first try was), else now."""
        try:
            check_app_signals(
                signals, now=at if at is not None else self.clock(), demo=self.settings.demo
            )
        except InvalidAppSignalsError as exc:
            raise invalid_signals(str(exc)) from None

    @property
    def idle(self) -> timedelta:
        return timedelta(minutes=self.settings.session_idle_minutes)

    @property
    def max_session(self) -> timedelta:
        return timedelta(hours=self.settings.session_max_hours)


# --- Idempotency -------------------------------------------------------------------------


@dataclass(frozen=True)
class Call:
    """One state-changing request: its idempotency scope and key, and its event time."""

    scope: str
    key: str
    started_at: datetime

    @property
    def event_id(self) -> UUID:
        return event_id_for(self.key)


@dataclass(frozen=True)
class Answer:
    status_code: int
    body: dict[str, Any]
    replayed: bool


#: An in-progress record older than this is taken over by a retry (the first try died).
STALE_AFTER_S = 30.0
_TOKEN_FIELDS = (("session", "token", "session"), (None, "flow_token", "flow"))


def _strip_tokens(body: dict[str, Any]) -> dict[str, Any]:
    """The answer as stored: tokens are re-derived on replay, never kept in clear."""
    stored = json.loads(json.dumps(body))
    for parent, name, _ in _TOKEN_FIELDS:
        holder = stored.get(parent) if parent else stored
        if isinstance(holder, dict) and holder.get(name) is not None:
            holder[name] = "<derived>"
    return dict(stored)


def _restore_tokens(ctx: BankContext, call: Call, body: dict[str, Any]) -> dict[str, Any]:
    restored = json.loads(json.dumps(body))
    for parent, name, purpose in _TOKEN_FIELDS:
        holder = restored.get(parent) if parent else restored
        if isinstance(holder, dict) and holder.get(name) == "<derived>":
            holder[name] = derive_token(ctx.secret, call.scope, call.key, purpose)
    return dict(restored)


async def _check_replayed_session(ctx: BankContext, body: dict[str, Any]) -> None:
    """A replay never hands back a dead session token (QA 5.3 m7): once the session was
    logged out, revoked or timed out, the replay answers ``401 SESSION_EXPIRED`` instead of
    re-issuing one, since a new session needs a new decision."""
    holder = body.get("session")
    token = holder.get("token") if isinstance(holder, dict) else None
    if not isinstance(token, str):
        return
    session = await ctx.store.session(sha256_hex(token))
    if session is None or _ended(ctx, session, ctx.clock()) is not None:
        raise BankError(401, "SESSION_EXPIRED", "that session has ended; log in again")


def _ended(ctx: BankContext, session: Session, now: datetime) -> str | None:
    """Why a session can no longer be used, or ``None``."""
    if session.revoked_at is not None:
        return "revoked"
    if now - session.last_seen_at > ctx.idle:
        return "idle"
    if now - session.created_at > ctx.max_session:
        return "lifetime"
    return None


async def run_idempotent(
    ctx: BankContext,
    *,
    scope: str,
    key: str,
    request: dict[str, Any],
    operation: Callable[[Call], Awaitable[dict[str, Any]]],
) -> Answer:
    """Run ``operation`` once per (scope, key); a retry replays the recorded answer.

    Only a success is recorded. An error aborts the record, and a retry with the same key
    and body runs again with the first try's event time (the orchestrator's idempotency
    fingerprint covers it). The fingerprint is an HMAC, so a short password inside cannot
    be guessed back from it.
    """
    canonical = json.dumps(request, sort_keys=True, separators=(",", ":"), default=str)
    fingerprint = request_fingerprint(ctx.secret, canonical)
    record, owned = await ctx.store.idempotency_begin(
        scope, key, fingerprint, ctx.clock(), STALE_AFTER_S
    )
    if record.fingerprint != fingerprint:
        raise BankError(
            422, "IDEMPOTENCY_KEY_REUSED", "this Idempotency-Key was used for another request"
        )
    call = Call(scope=scope, key=key, started_at=record.started_at)
    if not owned:
        if record.state is IdempotencyState.DONE and record.body is not None:
            body = _restore_tokens(ctx, call, record.body)
            await _check_replayed_session(ctx, body)
            return Answer(status_code=record.status_code or 200, body=body, replayed=True)
        raise BankError(409, "IDEMPOTENCY_REQUEST_IN_PROGRESS", "the same request is still running")
    try:
        body = await operation(call)
    except BaseException:
        await ctx.store.idempotency_abort(scope, key)
        raise
    await ctx.store.idempotency_finish(scope, key, 200, _strip_tokens(body))
    return Answer(status_code=200, body=body, replayed=False)


# --- Sessions ----------------------------------------------------------------------------


class SessionOut(BaseModel):
    token: str
    idle_timeout_seconds: int
    handle: str
    first_name: str
    password_set: bool


async def issue_session(
    ctx: BankContext, call: Call, customer: Customer, binding_id: UUID
) -> tuple[Session, SessionOut]:
    """A session bound to one customer and one install; only its SHA-256 is stored."""
    token = derive_token(ctx.secret, call.scope, call.key, "session")
    now = ctx.clock()
    session = Session(
        token_sha256=sha256_hex(token),
        customer_no=customer.customer_no,
        binding_id=binding_id,
        created_at=now,
        last_seen_at=now,
    )
    out = SessionOut(
        token=token,
        idle_timeout_seconds=int(ctx.idle.total_seconds()),
        handle=customer.handle,
        first_name=customer.first_name,
        password_set=customer.password_hash is not None,
    )
    return session, out


def flow_token(ctx: BankContext, call: Call) -> str:
    return derive_token(ctx.secret, call.scope, call.key, "flow")


@dataclass(frozen=True)
class Authenticated:
    session: Session
    customer: Customer


async def authenticate(ctx: BankContext, token: str | None) -> Authenticated:
    """The session of a bearer token, touched; ``401`` when missing, revoked, idle or past
    its absolute lifetime."""
    if not token:
        raise BankError(401, "UNAUTHENTICATED", "a session token is required")
    session = await ctx.store.session(sha256_hex(token))
    if session is None or session.revoked_at is not None:
        raise BankError(401, "UNAUTHENTICATED", "the session token is not valid")
    now = ctx.clock()
    binding = await ctx.store.binding(session.binding_id)
    if binding is None or binding.unbound_at is not None:
        await ctx.store.revoke_session(session.token_sha256, now)
        raise BankError(401, "UNAUTHENTICATED", "this install is no longer bound")
    ended = _ended(ctx, session, now)
    if ended is not None:
        await ctx.store.revoke_session(session.token_sha256, now)
        raise BankError(
            401, "SESSION_EXPIRED", "the session ended (idle timeout or maximum lifetime)"
        )
    customer = await ctx.store.customer(session.customer_no)
    if customer is None:  # pragma: no cover - sessions only exist for customers
        raise BankError(401, "UNAUTHENTICATED", "the session token is not valid")
    await ctx.store.touch_session(session.token_sha256, now)
    return Authenticated(session=session, customer=customer)


# --- Decisions ---------------------------------------------------------------------------


async def decide(
    ctx: BankContext,
    call: Call,
    *,
    use_case: str,
    customer_no: int,
    cpf: str,
    install_id: UUID,
    signals: AppSignals | None,
    value: Decimal | None = None,
) -> Decision:
    """One orchestrator decision for this call. The signals go as the app sent them.

    Raises ``OrchestratorUnavailableError`` or ``OrchestratorRejectedError``.
    """
    request = DecisionRequest(
        event_id=call.event_id,
        cost_center=ctx.settings.aao_cost_center,
        business_unit=ctx.settings.aao_business_unit,
        use_case=use_case,
        subject_id=subject_id(customer_no),
        device_id=ctx.device_id(install_id),
        value_brl=value,
        timestamp=call.started_at,
        customer_document=cpf,
        app_signals=signals.forwarded() if signals is not None else None,
    )
    return await ctx.orchestrator.decide(request, call.key)


async def log_event(
    ctx: BankContext,
    decision_event: UUID,
    *,
    use_case: str,
    outcome: str,
    customer_no: int | None,
    signals: AppSignals | None,
    amount: Decimal | None = None,
    why: WhyCategory | None = None,
    review_deadline: datetime | None = None,
) -> None:
    """The demo panel's event log (design DEMO-01): only in demo mode, marker only."""
    if not ctx.settings.demo:
        return
    await ctx.store.add_event_log(
        EventLogEntry(
            event_id=decision_event,
            occurred_at=ctx.clock(),
            use_case=use_case,
            outcome=outcome,
            customer_no=customer_no,
            amount_brl=amount,
            why_category=why,
            review_deadline=review_deadline,
            scenario=signals.scenario.value if signals and signals.scenario else None,
        )
    )


def masked(customer_cpf: str) -> str:
    return mask_cpf(customer_cpf)
