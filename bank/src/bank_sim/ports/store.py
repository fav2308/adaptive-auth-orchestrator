"""The bank's store. Facts (ledger, login records, demo log) are append-only."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any, Protocol
from uuid import UUID

from bank_sim.domain.models import (
    Binding,
    Customer,
    EventLogEntry,
    IdempotencyRecord,
    Identity,
    LedgerEntry,
    LedgerKind,
    LoginRecord,
    Operation,
    OperationStatus,
    Pending,
    PendingStatus,
    Session,
)


class InsufficientFundsError(Exception):
    """The ledger entries would take the balance below zero; nothing was written."""


class ConflictError(Exception):
    """A unique fact already exists (an identity already has an account, an event id...)."""


class DailyLimitExceededError(Exception):
    """The ledger entries would take today's outgoing Pix above the limit; nothing written."""


class CreditLimitExceededError(Exception):
    """The entries would take the customer's outstanding credit above their limit."""


@dataclass(frozen=True)
class DailyLimit:
    """Checked under the customer's lock with the entries it guards (QA 5.3 M2)."""

    since: datetime
    max_brl: Decimal


_PIX_OUT_KINDS = frozenset({LedgerKind.PIX_OUT, LedgerKind.PIX_HOLD})


def credit_disbursed(entries: Iterable[LedgerEntry]) -> Decimal:
    """Credit disbursed by these entries. No repayment exists yet, so everything disbursed is
    outstanding (PM, 2026-12-23: outstanding credit reduces the available limit)."""
    return sum(
        (e.amount_brl for e in entries if e.kind is LedgerKind.CREDIT_DISBURSEMENT), Decimal(0)
    )


def pix_outgoing(entries: Iterable[LedgerEntry]) -> Decimal:
    """Outgoing Pix of these entries: sent and held, less holds released (a hold turned into
    a Pix counts once)."""
    total = Decimal(0)
    for e in entries:
        # Sent and held amounts are negative, a release positive: all subtract.
        if e.kind in _PIX_OUT_KINDS or e.kind is LedgerKind.PIX_HOLD_RELEASE:
            total -= e.amount_brl
    return total


class BankStore(Protocol):
    # Identities and customers
    async def identities(self) -> Sequence[Identity]: ...
    async def identity(self, identity_id: str) -> Identity | None: ...
    async def customer(self, customer_no: int) -> Customer | None: ...
    async def customer_by_handle(self, handle: str) -> Customer | None: ...
    async def customers(self) -> Sequence[Customer]: ...
    async def set_password(self, customer_no: int, password_hash: str) -> bool:
        """Only when none is set yet; ``False`` otherwise."""
        ...

    async def reserve_login_attempt(
        self, customer_no: int, *, now: datetime, lock_after: int, locked_until: datetime
    ) -> int | None:
        """Atomically count one password attempt before it is checked (QA 5.3 M4).

        ``None`` while the password is locked. Otherwise the attempt's number since the last
        success (an expired lock starts over at 1); the attempt that reaches ``lock_after``
        sets ``locked_until``. A correct password then calls ``reset_login_failures``.
        """
        ...

    async def reset_login_failures(self, customer_no: int) -> None: ...

    # Bindings and sessions
    async def bindings(self, customer_no: int) -> Sequence[Binding]: ...
    async def binding(self, binding_id: UUID) -> Binding | None: ...
    async def create_session(self, session: Session) -> None: ...
    async def session(self, token_sha256: str) -> Session | None: ...
    async def touch_session(self, token_sha256: str, at: datetime) -> None: ...
    async def revoke_session(self, token_sha256: str, at: datetime) -> None: ...
    async def open_account(
        self, customer: Customer, opening: LedgerEntry, binding: Binding, session: Session
    ) -> None:
        """Customer, opening credit, first binding and session together; ``ConflictError``
        if the identity already has an account."""
        ...

    async def bind(
        self, binding: Binding, session: Session, replace: UUID | None, *, max_active: int
    ) -> None:
        """Bind an install (unbinding ``replace`` and revoking its sessions first) and open
        a session, together. ``ConflictError`` above ``max_active``."""
        ...

    # Pending actions
    async def create_pending(self, pending: Pending) -> None: ...
    async def pending_by_challenge(self, challenge_id: UUID) -> Pending | None: ...
    async def finish_pending(self, pending_id: UUID, status: PendingStatus) -> bool:
        """From ``pending`` only; ``False`` when another request finished it first. Clears
        the held device credential verifier either way it ends."""
        ...

    # Operations and the ledger
    async def create_operation(
        self,
        operation: Operation,
        entries: Sequence[LedgerEntry],
        *,
        require_funds: bool,
        daily_limit: DailyLimit | None = None,
        credit_limit: Decimal | None = None,
    ) -> None:
        """Raises ``InsufficientFundsError``, ``DailyLimitExceededError``,
        ``CreditLimitExceededError`` (outstanding credit plus these entries above
        ``credit_limit``) or ``ConflictError`` (event id taken); nothing is written then."""
        ...

    async def operation_by_event(self, event_id: UUID) -> Operation | None: ...

    async def transition_operation(
        self,
        operation_id: UUID,
        expected: OperationStatus,
        changes: dict[str, Any],
        entries: Sequence[LedgerEntry],
        *,
        require_funds: bool,
        daily_limit: DailyLimit | None = None,
        credit_limit: Decimal | None = None,
    ) -> Operation | None:
        """Compare-and-set the status with its ledger entries; ``None`` if not ``expected``.
        Raises ``InsufficientFundsError``, ``DailyLimitExceededError`` or
        ``CreditLimitExceededError`` (nothing written)."""
        ...

    async def operation(self, operation_id: UUID) -> Operation | None: ...
    async def operations(self, customer_no: int, limit: int) -> Sequence[Operation]: ...
    async def balance(self, customer_no: int) -> Decimal: ...
    async def ledger(self, customer_no: int, limit: int) -> Sequence[LedgerEntry]: ...
    async def credit_outstanding(self, customer_no: int) -> Decimal:
        """Credit disbursed to the customer (see ``credit_disbursed``)."""
        ...

    async def pix_out_since(self, customer_no: int, since: datetime) -> Decimal:
        """Outgoing Pix (sent and held) since ``since``."""
        ...

    # Facts for the security center and the demo panel
    async def add_login_record(self, record: LoginRecord) -> None: ...
    async def login_records(self, customer_no: int, since: datetime) -> Sequence[LoginRecord]: ...
    async def add_event_log(self, entry: EventLogEntry) -> None: ...
    async def event_log(self, customer_no: int, limit: int) -> Sequence[EventLogEntry]: ...

    # Idempotency
    async def idempotency_begin(
        self, scope: str, key: str, fingerprint: str, now: datetime, stale_after_s: float
    ) -> tuple[IdempotencyRecord, bool]:
        """The record and whether this request now owns it.

        Owned: newly inserted, or an ``aborted`` or stale ``in_progress`` record taken over:
        same ``started_at`` (the event time the orchestrator saw), ``claimed_at`` refreshed so
        a second retry cannot take it over at once. Not owned: ``done`` (replay it) or a fresh
        ``in_progress`` (the caller answers 409). The fingerprint is compared by the caller.
        """
        ...

    async def idempotency_finish(
        self, scope: str, key: str, status_code: int, body: dict[str, Any]
    ) -> None: ...
    async def idempotency_abort(self, scope: str, key: str) -> None: ...
