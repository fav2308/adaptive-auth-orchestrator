"""API keys stored in Postgres, served from a refreshed in-memory snapshot.

Authentication runs on every request, so it never waits on the database; a revoked key is
rejected within one refresh interval (AAO_CATALOG_REFRESH_SECONDS).
"""

import asyncio
import logging
from datetime import datetime
from typing import Any

from sqlalchemy import insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from orchestrator.adapters.api_keys_memory import InMemoryApiKeyStore
from orchestrator.domain.api_key import ApiKey
from orchestrator.infra.db import api_key, api_key_revocation

logger = logging.getLogger(__name__)


def _from_row(row: Any) -> ApiKey:
    return ApiKey(
        key_id=row.key_id,
        consumer_id=row.consumer_id,
        key_hash=row.key_hash,
        created_at=row.created_at,
        approved_by=row.approved_by,
        revoked_at=row.revoked_at,
    )


class PostgresApiKeyRepository:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def all(self) -> list[ApiKey]:
        query = (
            select(api_key, api_key_revocation.c.revoked_at)
            .outerjoin(api_key_revocation, api_key.c.key_id == api_key_revocation.c.key_id)
            .order_by(api_key.c.consumer_id, api_key.c.created_at)
        )
        async with self._engine.connect() as conn:
            return [_from_row(r) for r in await conn.execute(query)]

    async def add(self, key: ApiKey) -> bool:
        """Store a key; ``False`` if that key_id already exists with the same hash."""
        try:
            async with self._engine.begin() as conn:
                await conn.execute(
                    insert(api_key).values(
                        key_id=key.key_id,
                        consumer_id=key.consumer_id,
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
                    insert(api_key_revocation).values(
                        key_id=key_id, revoked_at=at, revoked_by=revoked_by
                    )
                )
        except IntegrityError:  # concurrent revocation
            return False
        return True


class PostgresApiKeyStore:
    def __init__(self, repository: PostgresApiKeyRepository) -> None:
        self._repository = repository
        self._snapshot = InMemoryApiKeyStore()

    async def refresh(self) -> int:
        self._snapshot = InMemoryApiKeyStore(await self._repository.all())
        return len(self._snapshot.keys)

    async def find(self, key_id: str) -> ApiKey | None:
        return await self._snapshot.find(key_id)

    async def refresh_forever(self, interval_seconds: float) -> None:
        """Background loop; a failed refresh keeps serving the last good snapshot."""
        while True:
            await asyncio.sleep(interval_seconds)
            try:
                await self.refresh()
            except Exception:
                logger.exception("API key refresh failed; serving the last snapshot")
