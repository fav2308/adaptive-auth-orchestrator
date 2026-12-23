"""Postgres store (SQLAlchemy Core over asyncpg), database ``bank`` (ADR-0052 §1).

Each method is one transaction. Money moves lock the customer's row (``FOR UPDATE``), so
two Pix of one customer cannot both spend the same balance.
"""

from collections.abc import Sequence
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Column,
    DateTime,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
    Text,
    and_,
    func,
    insert,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine

from bank_sim.domain.models import (
    Binding,
    Customer,
    EventLogEntry,
    IdempotencyRecord,
    IdempotencyState,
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
from bank_sim.domain.synthetic import IDENTITY_POOL
from bank_sim.ports.store import (
    ConflictError,
    CreditLimitExceededError,
    DailyLimit,
    DailyLimitExceededError,
    InsufficientFundsError,
    credit_disbursed,
    pix_outgoing,
)

_TS = DateTime(timezone=True)
_MONEY = Numeric(12, 2)
_md = MetaData()

customer_t = Table(
    "bank_customer",
    _md,
    Column("customer_no", Integer, primary_key=True),
    Column("handle", Text),
    Column("name", Text),
    Column("cpf", String(11)),
    Column("phone", Text),
    Column("email", Text),
    Column("account_number", Text),
    Column("password_hash", Text),
    Column("credit_limit_brl", _MONEY),
    Column("identity_id", Text),
    Column("created_at", _TS),
    Column("failed_logins", Integer),
    Column("locked_until", _TS),
)
binding_t = Table(
    "bank_binding",
    _md,
    Column("binding_id", PgUUID(as_uuid=True), primary_key=True),
    Column("customer_no", Integer),
    Column("install_id", PgUUID(as_uuid=True)),
    Column("credential_hmac", String(64)),
    Column("bound_at", _TS),
    Column("last_seen_at", _TS),
    Column("unbound_at", _TS),
)
session_t = Table(
    "bank_session",
    _md,
    Column("token_sha256", String(64), primary_key=True),
    Column("customer_no", Integer),
    Column("binding_id", PgUUID(as_uuid=True)),
    Column("created_at", _TS),
    Column("last_seen_at", _TS),
    Column("revoked_at", _TS),
)
operation_t = Table(
    "bank_operation",
    _md,
    Column("operation_id", PgUUID(as_uuid=True), primary_key=True),
    Column("customer_no", Integer),
    Column("kind", Text),
    Column("event_id", PgUUID(as_uuid=True)),
    Column("amount_brl", _MONEY),
    Column("details", JSONB),
    Column("status", Text),
    Column("created_at", _TS),
    Column("updated_at", _TS),
    Column("why_category", Text),
    Column("review_deadline", _TS),
    Column("result", Text),
    Column("review_origin", Text),
)
pending_t = Table(
    "bank_pending",
    _md,
    Column("pending_id", PgUUID(as_uuid=True), primary_key=True),
    Column("kind", Text),
    Column("event_id", PgUUID(as_uuid=True)),
    Column("challenge_id", PgUUID(as_uuid=True)),
    Column("why_category", Text),
    Column("created_at", _TS),
    Column("expires_at", _TS),
    Column("status", Text),
    Column("customer_no", Integer),
    Column("identity_id", Text),
    Column("operation_id", PgUUID(as_uuid=True)),
    Column("binding_id", PgUUID(as_uuid=True)),
    Column("flow_token_sha256", String(64)),
    Column("install_id", PgUUID(as_uuid=True)),
    Column("credential_hmac", String(64)),
    Column("replace_binding_id", PgUUID(as_uuid=True)),
    Column("scenario", Text),
)
ledger_t = Table(
    "bank_ledger_entry",
    _md,
    Column("seq", Integer, primary_key=True),
    Column("entry_id", PgUUID(as_uuid=True)),
    Column("customer_no", Integer),
    Column("kind", Text),
    Column("amount_brl", _MONEY),
    Column("created_at", _TS),
    Column("operation_id", PgUUID(as_uuid=True)),
)
login_t = Table(
    "bank_login_record",
    _md,
    Column("seq", Integer),
    Column("record_id", PgUUID(as_uuid=True), primary_key=True),
    Column("customer_no", Integer),
    Column("occurred_at", _TS),
    Column("result", Text),
    Column("binding_id", PgUUID(as_uuid=True)),
    Column("factor", Text),
    Column("region", Text),
)
event_t = Table(
    "bank_event_log",
    _md,
    Column("seq", Integer, primary_key=True),
    Column("event_id", PgUUID(as_uuid=True)),
    Column("occurred_at", _TS),
    Column("use_case", Text),
    Column("outcome", Text),
    Column("customer_no", Integer),
    Column("amount_brl", _MONEY),
    Column("why_category", Text),
    Column("review_deadline", _TS),
    Column("scenario", Text),
)
idem_t = Table(
    "bank_idempotency",
    _md,
    Column("scope", Text, primary_key=True),
    Column("key", Text, primary_key=True),
    Column("fingerprint", String(64)),
    Column("state", Text),
    Column("started_at", _TS),
    Column("claimed_at", _TS),
    Column("status_code", Integer),
    Column("body", JSONB),
)


def async_url(url: str) -> str:
    return url.replace("postgresql://", "postgresql+asyncpg://", 1)


def _row(row: Any) -> dict[str, Any]:
    return dict(row._mapping)


def _ledger_values(entry: LedgerEntry) -> dict[str, Any]:
    return entry.model_dump(mode="python")


class PostgresStore:
    def __init__(self, engine: AsyncEngine, identities: Sequence[Identity] = IDENTITY_POOL) -> None:
        self._engine = engine
        self._identities = {i.identity_id: i for i in identities}

    @classmethod
    def from_url(cls, url: str) -> "PostgresStore":
        return cls(create_async_engine(async_url(url), pool_pre_ping=True))

    async def close(self) -> None:
        await self._engine.dispose()

    async def seed_customer(self, customer: Customer, opening: LedgerEntry) -> int:
        async with self._engine.begin() as conn:
            stmt = (
                pg_insert(customer_t)
                .values(**customer.model_dump(mode="python"))
                .on_conflict_do_nothing(index_elements=["customer_no"])
            )
            result = await conn.execute(stmt)
            if result.rowcount == 0:
                return 0
            await conn.execute(insert(ledger_t).values(**_ledger_values(opening)))
            return 1

    # Identities and customers
    async def identities(self) -> Sequence[Identity]:
        return sorted(self._identities.values(), key=lambda i: i.identity_id)

    async def identity(self, identity_id: str) -> Identity | None:
        return self._identities.get(identity_id)

    async def _one_customer(self, *where: Any) -> Customer | None:
        async with self._engine.connect() as conn:
            row = (await conn.execute(select(customer_t).where(*where))).first()
        return Customer.model_validate(_row(row)) if row else None

    async def customer(self, customer_no: int) -> Customer | None:
        return await self._one_customer(customer_t.c.customer_no == customer_no)

    async def customer_by_handle(self, handle: str) -> Customer | None:
        return await self._one_customer(customer_t.c.handle == handle)

    async def customers(self) -> Sequence[Customer]:
        async with self._engine.connect() as conn:
            rows = await conn.execute(select(customer_t).order_by(customer_t.c.customer_no))
        return [Customer.model_validate(_row(r)) for r in rows]

    async def set_password(self, customer_no: int, password_hash: str) -> bool:
        async with self._engine.begin() as conn:
            result = await conn.execute(
                update(customer_t)
                .where(
                    customer_t.c.customer_no == customer_no, customer_t.c.password_hash.is_(None)
                )
                .values(password_hash=password_hash)
            )
        return bool(result.rowcount)

    async def reserve_login_attempt(
        self, customer_no: int, *, now: datetime, lock_after: int, locked_until: datetime
    ) -> int | None:
        async with self._engine.begin() as conn:
            row = (
                await conn.execute(
                    select(customer_t.c.failed_logins, customer_t.c.locked_until)
                    .where(customer_t.c.customer_no == customer_no)
                    .with_for_update()
                )
            ).one()
            if row.locked_until is not None and row.locked_until > now:
                return None
            attempt = (0 if row.locked_until is not None else row.failed_logins) + 1
            await conn.execute(
                update(customer_t)
                .where(customer_t.c.customer_no == customer_no)
                .values(
                    failed_logins=attempt,
                    locked_until=locked_until if attempt >= lock_after else None,
                )
            )
            return int(attempt)

    async def reset_login_failures(self, customer_no: int) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(
                update(customer_t)
                .where(customer_t.c.customer_no == customer_no)
                .values(failed_logins=0, locked_until=None)
            )

    # Bindings and sessions
    async def bindings(self, customer_no: int) -> Sequence[Binding]:
        async with self._engine.connect() as conn:
            rows = await conn.execute(
                select(binding_t)
                .where(binding_t.c.customer_no == customer_no)
                .order_by(binding_t.c.bound_at)
            )
        return [Binding.model_validate(_row(r)) for r in rows]

    async def binding(self, binding_id: UUID) -> Binding | None:
        async with self._engine.connect() as conn:
            row = (
                await conn.execute(select(binding_t).where(binding_t.c.binding_id == binding_id))
            ).first()
        return Binding.model_validate(_row(row)) if row else None

    async def create_session(self, session: Session) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(
                pg_insert(session_t)
                .values(**session.model_dump(mode="python"))
                .on_conflict_do_nothing(index_elements=["token_sha256"])
            )

    async def session(self, token_sha256: str) -> Session | None:
        async with self._engine.connect() as conn:
            row = (
                await conn.execute(
                    select(session_t).where(session_t.c.token_sha256 == token_sha256)
                )
            ).first()
        return Session.model_validate(_row(row)) if row else None

    async def touch_session(self, token_sha256: str, at: datetime) -> None:
        async with self._engine.begin() as conn:
            binding_id = (
                await conn.execute(
                    update(session_t)
                    .where(session_t.c.token_sha256 == token_sha256)
                    .values(last_seen_at=at)
                    .returning(session_t.c.binding_id)
                )
            ).scalar_one()
            await conn.execute(
                update(binding_t)
                .where(binding_t.c.binding_id == binding_id)
                .values(last_seen_at=at)
            )

    async def revoke_session(self, token_sha256: str, at: datetime) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(
                update(session_t)
                .where(session_t.c.token_sha256 == token_sha256, session_t.c.revoked_at.is_(None))
                .values(revoked_at=at)
            )

    async def open_account(
        self, customer: Customer, opening: LedgerEntry, binding: Binding, session: Session
    ) -> None:
        try:
            async with self._engine.begin() as conn:
                await conn.execute(insert(customer_t).values(**customer.model_dump(mode="python")))
                await conn.execute(insert(ledger_t).values(**_ledger_values(opening)))
                await conn.execute(insert(binding_t).values(**binding.model_dump(mode="python")))
                await conn.execute(insert(session_t).values(**session.model_dump(mode="python")))
        except IntegrityError:
            raise ConflictError("the identity already has an account") from None

    async def bind(
        self, binding: Binding, session: Session, replace: UUID | None, *, max_active: int
    ) -> None:
        try:
            async with self._engine.begin() as conn:
                await self._lock_customer(conn, binding.customer_no)
                if (
                    await conn.execute(
                        select(binding_t.c.binding_id).where(
                            binding_t.c.binding_id == binding.binding_id
                        )
                    )
                ).first():
                    await conn.execute(
                        pg_insert(session_t)
                        .values(**session.model_dump(mode="python"))
                        .on_conflict_do_nothing(index_elements=["token_sha256"])
                    )
                    return
                active = [
                    _row(r)
                    for r in await conn.execute(
                        select(binding_t).where(
                            binding_t.c.customer_no == binding.customer_no,
                            binding_t.c.unbound_at.is_(None),
                        )
                    )
                ]
                replaced = next((b for b in active if b["binding_id"] == replace), None)
                if len(active) - (1 if replaced else 0) >= max_active:
                    raise ConflictError("too many bound installs")
                if replaced is not None:
                    await conn.execute(
                        update(binding_t)
                        .where(binding_t.c.binding_id == replace)
                        .values(unbound_at=binding.bound_at)
                    )
                    await conn.execute(
                        update(session_t)
                        .where(session_t.c.binding_id == replace, session_t.c.revoked_at.is_(None))
                        .values(revoked_at=binding.bound_at)
                    )
                await conn.execute(insert(binding_t).values(**binding.model_dump(mode="python")))
                await conn.execute(insert(session_t).values(**session.model_dump(mode="python")))
        except IntegrityError:
            raise ConflictError("the install is already bound") from None

    # Pending actions
    async def create_pending(self, pending: Pending) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(
                pg_insert(pending_t)
                .values(**pending.model_dump(mode="python"))
                .on_conflict_do_nothing(index_elements=["pending_id"])
            )

    async def pending_by_challenge(self, challenge_id: UUID) -> Pending | None:
        async with self._engine.connect() as conn:
            row = (
                await conn.execute(
                    select(pending_t).where(pending_t.c.challenge_id == challenge_id)
                )
            ).first()
        return Pending.model_validate(_row(row)) if row else None

    async def finish_pending(self, pending_id: UUID, status: PendingStatus) -> bool:
        async with self._engine.begin() as conn:
            result = await conn.execute(
                update(pending_t)
                .where(
                    pending_t.c.pending_id == pending_id,
                    pending_t.c.status == PendingStatus.PENDING.value,
                )
                .values(status=status.value, credential_hmac=None)
            )
        return bool(result.rowcount)

    # Operations and the ledger
    @staticmethod
    async def _lock_customer(conn: AsyncConnection, customer_no: int) -> None:
        await conn.execute(
            select(customer_t.c.customer_no)
            .where(customer_t.c.customer_no == customer_no)
            .with_for_update()
        )

    @staticmethod
    async def _balance_in(conn: AsyncConnection, customer_no: int) -> Decimal:
        total = (
            await conn.execute(
                select(func.coalesce(func.sum(ledger_t.c.amount_brl), 0)).where(
                    ledger_t.c.customer_no == customer_no
                )
            )
        ).scalar_one()
        return Decimal(total)

    async def _append(
        self,
        conn: AsyncConnection,
        customer_no: int,
        entries: Sequence[LedgerEntry],
        require_funds: bool,
        daily_limit: DailyLimit | None,
        credit_limit: Decimal | None = None,
    ) -> None:
        """Under the customer's lock: check the balance, today's Pix and the outstanding
        credit, then append."""
        if require_funds:
            after = await self._balance_in(conn, customer_no) + sum(
                (e.amount_brl for e in entries), Decimal(0)
            )
            if after < 0:
                raise InsufficientFundsError
        if daily_limit is not None:
            spent = await self._pix_out_in(conn, customer_no, daily_limit.since)
            if spent + pix_outgoing(entries) > daily_limit.max_brl:
                raise DailyLimitExceededError
        if credit_limit is not None:
            outstanding = await self._credit_in(conn, customer_no)
            if outstanding + credit_disbursed(entries) > credit_limit:
                raise CreditLimitExceededError
        for entry in entries:
            await conn.execute(insert(ledger_t).values(**_ledger_values(entry)))

    async def create_operation(
        self,
        operation: Operation,
        entries: Sequence[LedgerEntry],
        *,
        require_funds: bool,
        daily_limit: DailyLimit | None = None,
        credit_limit: Decimal | None = None,
    ) -> None:
        try:
            async with self._engine.begin() as conn:
                await self._lock_customer(conn, operation.customer_no)
                await conn.execute(
                    insert(operation_t).values(**operation.model_dump(mode="python"))
                )
                await self._append(
                    conn, operation.customer_no, entries, require_funds, daily_limit, credit_limit
                )
        except IntegrityError:
            raise ConflictError("event id already used") from None

    async def operation_by_event(self, event_id: UUID) -> Operation | None:
        async with self._engine.connect() as conn:
            row = (
                await conn.execute(select(operation_t).where(operation_t.c.event_id == event_id))
            ).first()
        return Operation.model_validate(_row(row)) if row else None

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
        async with self._engine.begin() as conn:
            row = (
                await conn.execute(
                    select(operation_t)
                    .where(operation_t.c.operation_id == operation_id)
                    .with_for_update()
                )
            ).first()
            if row is None or row.status != expected.value:
                return None
            await self._lock_customer(conn, row.customer_no)
            await self._append(
                conn, row.customer_no, entries, require_funds, daily_limit, credit_limit
            )
            values = {k: (v.value if hasattr(v, "value") else v) for k, v in changes.items()}
            updated = (
                await conn.execute(
                    update(operation_t)
                    .where(operation_t.c.operation_id == operation_id)
                    .values(**values)
                    .returning(*operation_t.c)
                )
            ).first()
        return Operation.model_validate(_row(updated))

    async def operation(self, operation_id: UUID) -> Operation | None:
        async with self._engine.connect() as conn:
            row = (
                await conn.execute(
                    select(operation_t).where(operation_t.c.operation_id == operation_id)
                )
            ).first()
        return Operation.model_validate(_row(row)) if row else None

    async def operations(self, customer_no: int, limit: int) -> Sequence[Operation]:
        async with self._engine.connect() as conn:
            rows = await conn.execute(
                select(operation_t)
                .where(operation_t.c.customer_no == customer_no)
                .order_by(operation_t.c.created_at.desc())
                .limit(limit)
            )
        return [Operation.model_validate(_row(r)) for r in rows]

    async def balance(self, customer_no: int) -> Decimal:
        async with self._engine.connect() as conn:
            return await self._balance_in(conn, customer_no)

    async def ledger(self, customer_no: int, limit: int) -> Sequence[LedgerEntry]:
        async with self._engine.connect() as conn:
            rows = await conn.execute(
                select(ledger_t)
                .where(ledger_t.c.customer_no == customer_no)
                .order_by(ledger_t.c.seq.desc())
                .limit(limit)
            )
        return [
            LedgerEntry.model_validate({k: v for k, v in _row(r).items() if k != "seq"})
            for r in rows
        ]

    @staticmethod
    async def _pix_out_in(conn: AsyncConnection, customer_no: int, since: datetime) -> Decimal:
        rows = await conn.execute(
            select(ledger_t.c.kind, func.sum(ledger_t.c.amount_brl))
            .where(ledger_t.c.customer_no == customer_no, ledger_t.c.created_at >= since)
            .group_by(ledger_t.c.kind)
        )
        sums = {LedgerKind(kind): Decimal(total) for kind, total in rows}
        out = -sums.get(LedgerKind.PIX_OUT, Decimal(0)) - sums.get(LedgerKind.PIX_HOLD, Decimal(0))
        return out - sums.get(LedgerKind.PIX_HOLD_RELEASE, Decimal(0))

    @staticmethod
    async def _credit_in(conn: AsyncConnection, customer_no: int) -> Decimal:
        total = (
            await conn.execute(
                select(func.coalesce(func.sum(ledger_t.c.amount_brl), 0)).where(
                    ledger_t.c.customer_no == customer_no,
                    ledger_t.c.kind == LedgerKind.CREDIT_DISBURSEMENT.value,
                )
            )
        ).scalar_one()
        return Decimal(total)

    async def credit_outstanding(self, customer_no: int) -> Decimal:
        async with self._engine.connect() as conn:
            return await self._credit_in(conn, customer_no)

    async def pix_out_since(self, customer_no: int, since: datetime) -> Decimal:
        async with self._engine.connect() as conn:
            return await self._pix_out_in(conn, customer_no, since)

    # Facts
    async def add_login_record(self, record: LoginRecord) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(insert(login_t).values(**record.model_dump(mode="python")))

    async def login_records(self, customer_no: int, since: datetime) -> Sequence[LoginRecord]:
        async with self._engine.connect() as conn:
            rows = await conn.execute(
                select(login_t)
                .where(login_t.c.customer_no == customer_no, login_t.c.occurred_at >= since)
                .order_by(login_t.c.occurred_at.desc(), login_t.c.seq.desc())
            )
        return [
            LoginRecord.model_validate({k: v for k, v in _row(r).items() if k != "seq"})
            for r in rows
        ]

    async def add_event_log(self, entry: EventLogEntry) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(insert(event_t).values(**entry.model_dump(mode="python")))

    async def event_log(self, customer_no: int, limit: int) -> Sequence[EventLogEntry]:
        async with self._engine.connect() as conn:
            rows = await conn.execute(
                select(event_t)
                .where(event_t.c.customer_no == customer_no)
                .order_by(event_t.c.seq.desc())
                .limit(limit)
            )
        return [
            EventLogEntry.model_validate({k: v for k, v in _row(r).items() if k != "seq"})
            for r in rows
        ]

    # Idempotency
    async def idempotency_begin(
        self, scope: str, key: str, fingerprint: str, now: datetime, stale_after_s: float
    ) -> tuple[IdempotencyRecord, bool]:
        where = and_(idem_t.c.scope == scope, idem_t.c.key == key)
        async with self._engine.begin() as conn:
            inserted = (
                await conn.execute(
                    pg_insert(idem_t)
                    .values(
                        scope=scope,
                        key=key,
                        fingerprint=fingerprint,
                        state=IdempotencyState.IN_PROGRESS.value,
                        started_at=now,
                    )
                    .on_conflict_do_nothing(index_elements=["scope", "key"])
                )
            ).rowcount
            row = (await conn.execute(select(idem_t).where(where).with_for_update())).first()
            record = IdempotencyRecord.model_validate(_row(row))
            if inserted:
                return record, True
            claimed = record.claimed_at or record.started_at
            stale = record.state is IdempotencyState.IN_PROGRESS and (
                now - claimed > timedelta(seconds=stale_after_s)
            )
            if record.fingerprint == fingerprint and (
                record.state is IdempotencyState.ABORTED or stale
            ):
                await conn.execute(
                    update(idem_t)
                    .where(where)
                    .values(state=IdempotencyState.IN_PROGRESS.value, claimed_at=now)
                )
                taken = {"state": IdempotencyState.IN_PROGRESS, "claimed_at": now}
                return record.model_copy(update=taken), True
            return record, False

    async def idempotency_finish(
        self, scope: str, key: str, status_code: int, body: dict[str, Any]
    ) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(
                update(idem_t)
                .where(idem_t.c.scope == scope, idem_t.c.key == key)
                .values(state=IdempotencyState.DONE.value, status_code=status_code, body=body)
            )

    async def idempotency_abort(self, scope: str, key: str) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(
                update(idem_t)
                .where(idem_t.c.scope == scope, idem_t.c.key == key)
                .values(state=IdempotencyState.ABORTED.value)
            )
