"""Consumer registry stored in Postgres (append-only versions), served from memory.

Like the price catalog, lookups never hit the database in the critical path: a snapshot of
the latest version of each consumer is refreshed in the background. A deactivated consumer
is therefore rejected within one refresh interval.
"""

import asyncio
import logging
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, insert, select, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from orchestrator.adapters.consumer_registry_memory import InMemoryConsumerRegistry
from orchestrator.domain.consumer import Consumer, next_version
from orchestrator.infra.db import consumer_version

logger = logging.getLogger(__name__)

#: Serializes registry loads ("CONS") so versions are numbered without races.
CONSUMER_REGISTRY_LOCK_KEY = 0x434F4E53


def _from_row(row: Any) -> Consumer:
    return Consumer.model_validate(
        {
            "consumer_id": row.consumer_id,
            "cost_center": row.cost_center,
            "business_unit": row.business_unit,
            "allowed_use_cases": row.allowed_use_cases,
            "monthly_budget_brl": row.monthly_budget_brl,
            "active": row.active,
            "demo": row.demo,
            "policy_overrides": row.policy_overrides,
            "version": row.version,
            "approved_by": row.approved_by,
        }
    )


async def _latest(conn: AsyncConnection) -> list[Consumer]:
    newest = (
        select(consumer_version.c.consumer_id, func.max(consumer_version.c.version).label("v"))
        .group_by(consumer_version.c.consumer_id)
        .subquery()
    )
    query = (
        select(consumer_version)
        .join(
            newest,
            (consumer_version.c.consumer_id == newest.c.consumer_id)
            & (consumer_version.c.version == newest.c.v),
        )
        .order_by(consumer_version.c.consumer_id)
    )
    return [_from_row(r) for r in await conn.execute(query)]


class PostgresConsumerRepository:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def latest(self) -> list[Consumer]:
        async with self._engine.connect() as conn:
            return await _latest(conn)

    async def history(self, consumer_id: str) -> list[Consumer]:
        query = (
            select(consumer_version)
            .where(consumer_version.c.consumer_id == consumer_id)
            .order_by(consumer_version.c.version)
        )
        async with self._engine.connect() as conn:
            return [_from_row(r) for r in await conn.execute(query)]

    async def add(self, proposed: Consumer, loaded_at: datetime) -> Consumer | None:
        """Append a new version if the data changed; returns it, or ``None`` if unchanged."""
        async with self._engine.begin() as conn:
            await conn.execute(
                text("SELECT pg_advisory_xact_lock(:key)"), {"key": CONSUMER_REGISTRY_LOCK_KEY}
            )
            current = {c.consumer_id: c for c in await _latest(conn)}
            record = next_version(current.get(proposed.consumer_id), proposed)
            if record is None:
                return None
            await conn.execute(
                insert(consumer_version).values(
                    consumer_id=record.consumer_id,
                    version=record.version,
                    cost_center=record.cost_center,
                    business_unit=record.business_unit,
                    allowed_use_cases=sorted(u.value for u in record.allowed_use_cases),
                    monthly_budget_brl=record.monthly_budget_brl,
                    active=record.active,
                    demo=record.demo,
                    policy_overrides={
                        u.value: o.model_dump(mode="json")
                        for u, o in sorted(record.policy_overrides.items())
                    },
                    approved_by=record.approved_by,
                    loaded_at=loaded_at,
                )
            )
            return record


class PostgresConsumerRegistry:
    def __init__(self, repository: PostgresConsumerRepository) -> None:
        self._repository = repository
        self._snapshot = InMemoryConsumerRegistry()

    async def refresh(self) -> int:
        """Reload the latest version of every consumer; returns how many are loaded."""
        self._snapshot = InMemoryConsumerRegistry(await self._repository.latest())
        return len(self._snapshot.consumers)

    async def get(self, consumer_id: str) -> Consumer | None:
        return await self._snapshot.get(consumer_id)

    async def cost_centers(self) -> list[tuple[str, str]]:
        return await self._snapshot.cost_centers()

    async def budget_for(self, cost_center: str) -> Decimal | None:
        return await self._snapshot.budget_for(cost_center)

    async def refresh_forever(self, interval_seconds: float) -> None:
        """Background loop; a failed refresh keeps serving the last good snapshot."""
        while True:
            await asyncio.sleep(interval_seconds)
            try:
                await self.refresh()
            except Exception:
                logger.exception("consumer registry refresh failed; serving the last snapshot")
