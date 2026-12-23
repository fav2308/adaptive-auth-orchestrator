"""Empty the bank's test database (SYNTHETIC data only; never point it at a real one)."""

import asyncpg

from bank_sim.infra.migrate import plain_url


async def reset(url: str) -> None:
    if not url.rstrip("/").endswith("_test"):
        msg = "refusing to reset a database whose name does not end in _test"
        raise RuntimeError(msg)
    conn = await asyncpg.connect(plain_url(url))
    try:
        await conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
    finally:
        await conn.close()
