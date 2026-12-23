"""Load the 5 SYNTHETIC customers into Postgres (no-op for those already there):
``python -m bank_sim.infra.seed``."""

import asyncio

from bank_sim.adapters.postgres_store import PostgresStore
from bank_sim.application.core import make_hasher
from bank_sim.application.seed import seed_rows
from bank_sim.config import Settings, get_settings


async def seed(settings: Settings) -> int:
    """How many customers were added."""
    if not settings.database_url:
        raise SystemExit("BANK_DATABASE_URL is not set")
    store = PostgresStore.from_url(settings.database_url)
    hasher = make_hasher(settings)
    added = 0
    try:
        for customer, opening in seed_rows(lambda p: str(hasher.hash(p))):
            added += await store.seed_customer(customer, opening)
    finally:
        await store.close()
    return added


def main() -> None:  # pragma: no cover - thin CLI over seed()
    print("customers added:", asyncio.run(seed(get_settings())))


if __name__ == "__main__":  # pragma: no cover
    main()
