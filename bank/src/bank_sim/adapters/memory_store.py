"""In-memory store: tests and a quick local run. One lock makes each method atomic."""

import asyncio
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from bank_sim.domain.models import (
    Binding,
    Customer,
    EventLogEntry,
    IdempotencyRecord,
    IdempotencyState,
    Identity,
    LedgerEntry,
    LoginRecord,
    Operation,
    OperationStatus,
    Pending,
    PendingStatus,
    Session,
)
from bank_sim.ports.store import (
    ConflictError,
    CreditLimitExceededError,
    DailyLimit,
    DailyLimitExceededError,
    InsufficientFundsError,
    credit_disbursed,
    pix_outgoing,
)


def _newest_first[T](items: list[T], when: Callable[[T], datetime]) -> list[T]:
    """Newest first; for the same instant, the last recorded first (as Postgres' ``seq``)."""
    order = sorted(enumerate(items), key=lambda pair: (when(pair[1]), pair[0]), reverse=True)
    return [item for _, item in order]


class MemoryStore:
    def __init__(self, identities: Sequence[Identity] = ()) -> None:
        self._lock = asyncio.Lock()
        self._identities = {i.identity_id: i for i in identities}
        self._customers: dict[int, Customer] = {}
        self._bindings: dict[UUID, Binding] = {}
        self._sessions: dict[str, Session] = {}
        self._pending: dict[UUID, Pending] = {}
        self._operations: dict[UUID, Operation] = {}
        self._ledger: list[LedgerEntry] = []
        self._logins: list[LoginRecord] = []
        self._events: list[EventLogEntry] = []
        self._idem: dict[tuple[str, str], IdempotencyRecord] = {}

    # Seeding (not part of the port)
    async def seed_customer(self, customer: Customer, opening: LedgerEntry) -> int:
        """1 when added, 0 when the customer was there already."""
        async with self._lock:
            if customer.customer_no in self._customers:
                return 0
            self._customers[customer.customer_no] = customer
            self._ledger.append(opening)
            return 1

    # Identities and customers
    async def identities(self) -> Sequence[Identity]:
        return sorted(self._identities.values(), key=lambda i: i.identity_id)

    async def identity(self, identity_id: str) -> Identity | None:
        return self._identities.get(identity_id)

    async def customer(self, customer_no: int) -> Customer | None:
        return self._customers.get(customer_no)

    async def customer_by_handle(self, handle: str) -> Customer | None:
        return next((c for c in self._customers.values() if c.handle == handle), None)

    async def customers(self) -> Sequence[Customer]:
        return sorted(self._customers.values(), key=lambda c: c.customer_no)

    async def set_password(self, customer_no: int, password_hash: str) -> bool:
        async with self._lock:
            customer = self._customers[customer_no]
            if customer.password_hash is not None:
                return False
            self._customers[customer_no] = customer.model_copy(
                update={"password_hash": password_hash}
            )
            return True

    async def reserve_login_attempt(
        self, customer_no: int, *, now: datetime, lock_after: int, locked_until: datetime
    ) -> int | None:
        async with self._lock:
            customer = self._customers[customer_no]
            if customer.locked_until is not None and customer.locked_until > now:
                return None
            expired = customer.locked_until is not None
            attempt = (0 if expired else customer.failed_logins) + 1
            self._customers[customer_no] = customer.model_copy(
                update={
                    "failed_logins": attempt,
                    "locked_until": locked_until if attempt >= lock_after else None,
                }
            )
            return attempt

    async def reset_login_failures(self, customer_no: int) -> None:
        async with self._lock:
            customer = self._customers[customer_no]
            self._customers[customer_no] = customer.model_copy(
                update={"failed_logins": 0, "locked_until": None}
            )

    # Bindings and sessions
    async def bindings(self, customer_no: int) -> Sequence[Binding]:
        found = [b for b in self._bindings.values() if b.customer_no == customer_no]
        return sorted(found, key=lambda b: b.bound_at)

    async def binding(self, binding_id: UUID) -> Binding | None:
        return self._bindings.get(binding_id)

    async def create_session(self, session: Session) -> None:
        async with self._lock:
            self._sessions.setdefault(session.token_sha256, session)

    async def session(self, token_sha256: str) -> Session | None:
        return self._sessions.get(token_sha256)

    async def touch_session(self, token_sha256: str, at: datetime) -> None:
        async with self._lock:
            session = self._sessions[token_sha256]
            self._sessions[token_sha256] = session.model_copy(update={"last_seen_at": at})
            binding = self._bindings[session.binding_id]
            self._bindings[binding.binding_id] = binding.model_copy(update={"last_seen_at": at})

    async def revoke_session(self, token_sha256: str, at: datetime) -> None:
        async with self._lock:
            session = self._sessions[token_sha256]
            if session.revoked_at is None:
                self._sessions[token_sha256] = session.model_copy(update={"revoked_at": at})

    async def open_account(
        self, customer: Customer, opening: LedgerEntry, binding: Binding, session: Session
    ) -> None:
        async with self._lock:
            if customer.customer_no in self._customers or any(
                c.identity_id == customer.identity_id for c in self._customers.values()
            ):
                raise ConflictError("the identity already has an account")
            self._customers[customer.customer_no] = customer
            self._ledger.append(opening)
            self._bindings[binding.binding_id] = binding
            self._sessions[session.token_sha256] = session

    async def bind(
        self, binding: Binding, session: Session, replace: UUID | None, *, max_active: int
    ) -> None:
        async with self._lock:
            if binding.binding_id in self._bindings:
                self._sessions.setdefault(session.token_sha256, session)
                return
            active = [
                b
                for b in self._bindings.values()
                if b.customer_no == binding.customer_no and b.unbound_at is None
            ]
            if any(b.install_id == binding.install_id for b in active):
                raise ConflictError("the install is already bound")
            replaced = next((b for b in active if b.binding_id == replace), None)
            if len(active) - (1 if replaced else 0) >= max_active:
                raise ConflictError("too many bound installs")
            if replaced is not None:
                self._bindings[replaced.binding_id] = replaced.model_copy(
                    update={"unbound_at": binding.bound_at}
                )
                for token, s in self._sessions.items():
                    if s.binding_id == replaced.binding_id and s.revoked_at is None:
                        self._sessions[token] = s.model_copy(
                            update={"revoked_at": binding.bound_at}
                        )
            self._bindings[binding.binding_id] = binding
            self._sessions[session.token_sha256] = session

    # Pending actions
    async def create_pending(self, pending: Pending) -> None:
        async with self._lock:
            self._pending.setdefault(pending.pending_id, pending)

    async def pending_by_challenge(self, challenge_id: UUID) -> Pending | None:
        return next((p for p in self._pending.values() if p.challenge_id == challenge_id), None)

    async def finish_pending(self, pending_id: UUID, status: PendingStatus) -> bool:
        async with self._lock:
            pending = self._pending[pending_id]
            if pending.status is not PendingStatus.PENDING:
                return False
            self._pending[pending_id] = pending.model_copy(
                update={"status": status, "credential_hmac": None}
            )
            return True

    # Operations and the ledger
    def _check_funds(self, customer_no: int, entries: Sequence[LedgerEntry]) -> None:
        after = self._balance(customer_no) + sum((e.amount_brl for e in entries), Decimal(0))
        if after < 0:
            raise InsufficientFundsError

    def _check_limit(
        self, customer_no: int, entries: Sequence[LedgerEntry], limit: DailyLimit | None
    ) -> None:
        if limit is None:
            return
        spent = pix_outgoing(
            e for e in self._ledger if e.customer_no == customer_no and e.created_at >= limit.since
        )
        if spent + pix_outgoing(entries) > limit.max_brl:
            raise DailyLimitExceededError

    def _check_credit(
        self, customer_no: int, entries: Sequence[LedgerEntry], limit: Decimal | None
    ) -> None:
        if limit is None:
            return
        outstanding = credit_disbursed(e for e in self._ledger if e.customer_no == customer_no)
        if outstanding + credit_disbursed(entries) > limit:
            raise CreditLimitExceededError

    async def create_operation(
        self,
        operation: Operation,
        entries: Sequence[LedgerEntry],
        *,
        require_funds: bool,
        daily_limit: DailyLimit | None = None,
        credit_limit: Decimal | None = None,
    ) -> None:
        async with self._lock:
            if any(o.event_id == operation.event_id for o in self._operations.values()):
                raise ConflictError("event id already used")
            if require_funds:
                self._check_funds(operation.customer_no, entries)
            self._check_limit(operation.customer_no, entries, daily_limit)
            self._check_credit(operation.customer_no, entries, credit_limit)
            self._operations[operation.operation_id] = operation
            self._ledger.extend(entries)

    async def operation_by_event(self, event_id: UUID) -> Operation | None:
        return next((o for o in self._operations.values() if o.event_id == event_id), None)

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
        async with self._lock:
            operation = self._operations[operation_id]
            if operation.status is not expected:
                return None
            if require_funds:
                self._check_funds(operation.customer_no, entries)
            self._check_limit(operation.customer_no, entries, daily_limit)
            self._check_credit(operation.customer_no, entries, credit_limit)
            updated = operation.model_copy(update=changes)
            self._operations[operation_id] = updated
            self._ledger.extend(entries)
            return updated

    async def operation(self, operation_id: UUID) -> Operation | None:
        return self._operations.get(operation_id)

    async def operations(self, customer_no: int, limit: int) -> Sequence[Operation]:
        found = [o for o in self._operations.values() if o.customer_no == customer_no]
        return _newest_first(found, lambda o: o.created_at)[:limit]

    def _balance(self, customer_no: int) -> Decimal:
        return sum((e.amount_brl for e in self._ledger if e.customer_no == customer_no), Decimal(0))

    async def balance(self, customer_no: int) -> Decimal:
        return self._balance(customer_no)

    async def ledger(self, customer_no: int, limit: int) -> Sequence[LedgerEntry]:
        found = [e for e in self._ledger if e.customer_no == customer_no]
        return list(reversed(found))[:limit]

    async def credit_outstanding(self, customer_no: int) -> Decimal:
        return credit_disbursed(e for e in self._ledger if e.customer_no == customer_no)

    async def pix_out_since(self, customer_no: int, since: datetime) -> Decimal:
        return pix_outgoing(
            e for e in self._ledger if e.customer_no == customer_no and e.created_at >= since
        )

    # Facts
    async def add_login_record(self, record: LoginRecord) -> None:
        async with self._lock:
            self._logins.append(record)

    async def login_records(self, customer_no: int, since: datetime) -> Sequence[LoginRecord]:
        found = [r for r in self._logins if r.customer_no == customer_no and r.occurred_at >= since]
        # Newest first; for the same instant, the last recorded first.
        return _newest_first(found, lambda r: r.occurred_at)

    async def add_event_log(self, entry: EventLogEntry) -> None:
        async with self._lock:
            self._events.append(entry)

    async def event_log(self, customer_no: int, limit: int) -> Sequence[EventLogEntry]:
        found = [e for e in self._events if e.customer_no == customer_no]
        return _newest_first(found, lambda e: e.occurred_at)[:limit]

    # Idempotency
    async def idempotency_begin(
        self, scope: str, key: str, fingerprint: str, now: datetime, stale_after_s: float
    ) -> tuple[IdempotencyRecord, bool]:
        async with self._lock:
            existing = self._idem.get((scope, key))
            if existing is None:
                record = IdempotencyRecord(
                    scope=scope,
                    key=key,
                    fingerprint=fingerprint,
                    state=IdempotencyState.IN_PROGRESS,
                    started_at=now,
                )
                self._idem[(scope, key)] = record
                return record, True
            claimed = existing.claimed_at or existing.started_at
            stale = existing.state is IdempotencyState.IN_PROGRESS and now - claimed > (
                timedelta(seconds=stale_after_s)
            )
            if existing.fingerprint == fingerprint and (
                existing.state is IdempotencyState.ABORTED or stale
            ):
                taken = existing.model_copy(
                    update={"state": IdempotencyState.IN_PROGRESS, "claimed_at": now}
                )
                self._idem[(scope, key)] = taken
                return taken, True
            return existing, False

    async def idempotency_finish(
        self, scope: str, key: str, status_code: int, body: dict[str, Any]
    ) -> None:
        async with self._lock:
            record = self._idem[(scope, key)]
            self._idem[(scope, key)] = record.model_copy(
                update={"state": IdempotencyState.DONE, "status_code": status_code, "body": body}
            )

    async def idempotency_abort(self, scope: str, key: str) -> None:
        async with self._lock:
            record = self._idem[(scope, key)]
            self._idem[(scope, key)] = record.model_copy(update={"state": IdempotencyState.ABORTED})
