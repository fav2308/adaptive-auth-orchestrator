"""Price catalog stored in Postgres, served from memory.

``PostgresPriceCatalog`` keeps an :class:`InMemoryPriceCatalog` snapshot so ``price_for`` never
touches the database in the critical path. ``refresh`` reloads it (at startup and periodically);
a version with a future ``valid_from`` takes effect by itself once its time comes.
"""

import asyncio
import logging
from collections import defaultdict
from datetime import datetime
from typing import Any

from sqlalchemy import insert, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from orchestrator.adapters.price_catalog_memory import InMemoryPriceCatalog
from orchestrator.domain.pricing import (
    ItemPrice,
    PriceCatalogError,
    PriceEntry,
    PriceVersion,
    check_new_version,
    check_not_backdated,
)
from orchestrator.infra.db import price_entry

logger = logging.getLogger(__name__)

#: Serializes catalog loads ("PRIC") so two loaders cannot both pass the forward-only check.
PRICE_CATALOG_LOCK_KEY = 0x50524943


def _versions_from_rows(rows: Any) -> list[PriceVersion]:
    grouped: dict[str, list[Any]] = defaultdict(list)
    for row in rows:
        grouped[row.price_version].append(row)
    versions = [
        PriceVersion(
            price_version=label,
            valid_from=items[0].valid_from,
            approved_by=items[0].approved_by,
            prices=tuple(
                ItemPrice(item=r.item, provider=r.provider, unit_cost_brl=r.unit_cost_brl)
                for r in items
            ),
        )
        for label, items in grouped.items()
    ]
    return sorted(versions, key=lambda v: (v.valid_from, v.price_version))


class PostgresPriceRepository:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def versions(self) -> list[PriceVersion]:
        async with self._engine.connect() as conn:
            rows = await conn.execute(select(price_entry).order_by(price_entry.c.valid_from))
            return _versions_from_rows(rows)

    async def add(self, version: PriceVersion, loaded_at: datetime) -> bool:
        """Append a version; ``False`` if already loaded identically. Raises on rule breaks."""
        async with self._engine.begin() as conn:
            await conn.execute(
                text("SELECT pg_advisory_xact_lock(:key)"), {"key": PRICE_CATALOG_LOCK_KEY}
            )
            existing = _versions_from_rows(await conn.execute(select(price_entry)))
            if not check_new_version(existing, version):
                return False
            check_not_backdated(existing, version, loaded_at)
            try:
                await conn.execute(
                    insert(price_entry),
                    [
                        {
                            "price_version": version.price_version,
                            "item": p.item,
                            "provider": p.provider,
                            "unit_cost_brl": p.unit_cost_brl,
                            "valid_from": version.valid_from,
                            "approved_by": version.approved_by,
                            "loaded_at": loaded_at,
                        }
                        for p in version.prices
                    ],
                )
            except IntegrityError as exc:  # pragma: no cover - guarded by check_new_version
                raise PriceCatalogError(str(exc.orig)) from exc
        return True


class PostgresPriceCatalog:
    def __init__(self, repository: PostgresPriceRepository) -> None:
        self._repository = repository
        self._snapshot = InMemoryPriceCatalog()

    async def refresh(self) -> int:
        """Reload every version; returns how many are loaded."""
        self._snapshot = InMemoryPriceCatalog(await self._repository.versions())
        return len(self._snapshot.versions)

    def price_for(self, item: str, provider: str, at: datetime) -> PriceEntry:
        return self._snapshot.price_for(item, provider, at)

    async def refresh_forever(self, interval_seconds: float) -> None:
        """Background loop; a failed refresh keeps serving the last good snapshot."""
        while True:
            await asyncio.sleep(interval_seconds)
            try:
                await self.refresh()
            except Exception:
                logger.exception("price catalog refresh failed; serving the last snapshot")
