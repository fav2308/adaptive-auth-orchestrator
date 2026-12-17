"""Operator keys in Postgres (append-only), served from a refreshed in-memory snapshot."""

import asyncio
import logging
from datetime import datetime
from typing import Any

from sqlalchemy import insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from orchestrator.adapters.operator_keys_memory import InMemoryOperatorKeyStore
from orchestrator.domain.operator import OperatorKey, OperatorRole
from orchestrator.infra.db import operator_key, operator_key_revocation

logger = logging.getLogger(__name__)


def _from_row(row: Any) -> OperatorKey:
    return OperatorKey(
        key_id=row.key_id,
        operator_id=row.operator_id,
        role=OperatorRole(row.role),
        key_hash=row.key_hash,
        created_at=row.created_at,
        approved_by=row.approved_by,
        revoked_at=row.revoked_at,
    )


class PostgresOperatorKeyRepository:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def all(self) -> list[OperatorKey]:
        query = (
            select(operator_key, operator_key_revocation.c.revoked_at)
            .outerjoin(
                operator_key_revocation,
                operator_key.c.key_id == operator_key_revocation.c.key_id,
            )
            .order_by(operator_key.c.operator_id, operator_key.c.created_at)
        )
        async with self._engine.connect() as conn:
            return [_from_row(r) for r in await conn.execute(query)]

    async def add(self, key: OperatorKey) -> bool:
        """Store a key; ``False`` if that key_id already exists with the same hash."""
        try:
            async with self._engine.begin() as conn:
                await conn.execute(
                    insert(operator_key).values(
                        key_id=key.key_id,
                        operator_id=key.operator_id,
                        role=key.role.value,
                        key_hash=key.key_hash,
                        created_at=key.created_at,
                        approved_by=key.approved_by,
                    )
                )
        except IntegrityError as exc:
            existing = {k.key_id: k for k in await self.all()}.get(key.key_id)
            if existing is not None and existing.key_hash == key.key_hash:
                return False
            msg = f"key_id {key.key_id} already exists"
            raise ValueError(msg) from exc
        return True

    async def revoke(self, key_id: str, revoked_by: str, at: datetime) -> bool:
        """Revoke a key; ``False`` if it was already revoked. Unknown keys raise."""
        keys = {k.key_id: k for k in await self.all()}
        if key_id not in keys:
            msg = f"unknown key_id {key_id}"
            raise ValueError(msg)
        if keys[key_id].revoked_at is not None:
            return False
        try:
            async with self._engine.begin() as conn:
                await conn.execute(
                    insert(operator_key_revocation).values(
                        key_id=key_id, revoked_at=at, revoked_by=revoked_by
                    )
                )
        except IntegrityError:  # concurrent revocation
            return False
        return True


class PostgresOperatorKeyStore:
    def __init__(self, repository: PostgresOperatorKeyRepository) -> None:
        self._repository = repository
        self._snapshot = InMemoryOperatorKeyStore()

    async def refresh(self) -> int:
        self._snapshot = InMemoryOperatorKeyStore(await self._repository.all())
        return len(self._snapshot.keys)

    async def find(self, key_id: str) -> OperatorKey | None:
        return await self._snapshot.find(key_id)

    async def refresh_forever(self, interval_seconds: float) -> None:
        """Background loop; a failed refresh keeps serving the last good snapshot."""
        while True:
            await asyncio.sleep(interval_seconds)
            try:
                await self.refresh()
            except Exception:
                logger.exception("operator key refresh failed; serving the last snapshot")
