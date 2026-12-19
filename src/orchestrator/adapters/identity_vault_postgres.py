"""Identity links in Postgres (migration 0019, append-only, ADR-0051)."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from orchestrator.domain.identity import IdentityConflictError, IdentityLink
from orchestrator.infra.db import customer_identity


def _from_row(row: Any) -> IdentityLink:
    return IdentityLink(
        event_id=row.event_id,
        consumer_id=row.consumer_id,
        subject_id=row.subject_id,
        cpf_index=row.cpf_index,
        key_id=row.key_id,
        cpf_sealed=bytes(row.cpf_sealed),
        recorded_at=row.recorded_at,
    )


class PostgresIdentityVault:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def record(self, link: IdentityLink) -> bool:
        statement = (
            insert(customer_identity)
            .values(
                event_id=link.event_id,
                consumer_id=link.consumer_id,
                subject_id=link.subject_id,
                cpf_index=link.cpf_index,
                key_id=link.key_id,
                cpf_sealed=link.cpf_sealed,
                recorded_at=link.recorded_at,
            )
            .on_conflict_do_nothing(index_elements=["event_id"])
            .returning(customer_identity.c.event_id)
        )
        async with self._engine.begin() as conn:
            if (await conn.execute(statement)).first() is not None:
                return True
            existing = (
                await conn.execute(
                    select(customer_identity.c.cpf_index).where(
                        customer_identity.c.event_id == link.event_id
                    )
                )
            ).scalar_one()
        if existing != link.cpf_index:
            raise IdentityConflictError
        return False

    async def by_index(self, cpf_index: str, limit: int = 50) -> tuple[IdentityLink, ...]:
        query = (
            select(customer_identity)
            .where(customer_identity.c.cpf_index == cpf_index)
            .order_by(customer_identity.c.recorded_at.desc(), customer_identity.c.event_id.desc())
            .limit(limit)
        )
        async with self._engine.connect() as conn:
            return tuple(_from_row(r) for r in await conn.execute(query))

    async def latest_for(self, consumer_id: str, subject_id: str) -> IdentityLink | None:
        query = (
            select(customer_identity)
            .where(
                customer_identity.c.consumer_id == consumer_id,
                customer_identity.c.subject_id == subject_id,
            )
            .order_by(customer_identity.c.recorded_at.desc(), customer_identity.c.event_id.desc())
            .limit(1)
        )
        async with self._engine.connect() as conn:
            row = (await conn.execute(query)).first()
        return _from_row(row) if row is not None else None
