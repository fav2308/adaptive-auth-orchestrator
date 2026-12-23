"""Apply the bank's SQL migrations in order, once each: ``python -m bank_sim.infra.migrate``.

A plain runner (no Alembic): each ``NNNN_*.sql`` file runs in one transaction and is
recorded in ``bank_schema_migration``.
"""

import asyncio
from importlib import resources

import asyncpg

from bank_sim.config import get_settings

_LOCK = 0x42414E4B  # "BANK": one migrator at a time


def migrations() -> list[tuple[str, str]]:
    folder = resources.files("bank_sim.infra") / "migrations"
    files = sorted(f.name for f in folder.iterdir() if f.name.endswith(".sql"))
    return [(name, (folder / name).read_text(encoding="utf-8")) for name in files]


def plain_url(url: str) -> str:
    """asyncpg wants ``postgresql://``; accept the SQLAlchemy form too."""
    return url.replace("postgresql+asyncpg://", "postgresql://", 1)


async def migrate(url: str) -> list[str]:
    """The migrations applied now (empty when up to date)."""
    conn = await asyncpg.connect(plain_url(url))
    applied: list[str] = []
    try:
        await conn.execute("SELECT pg_advisory_lock($1)", _LOCK)
        await conn.execute(
            "CREATE TABLE IF NOT EXISTS bank_schema_migration "
            "(name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
        )
        done = {r["name"] for r in await conn.fetch("SELECT name FROM bank_schema_migration")}
        for name, sql in migrations():
            if name in done:
                continue
            async with conn.transaction():
                await conn.execute(sql)
                await conn.execute("INSERT INTO bank_schema_migration (name) VALUES ($1)", name)
            applied.append(name)
    finally:
        await conn.execute("SELECT pg_advisory_unlock($1)", _LOCK)
        await conn.close()
    return applied


def main() -> None:  # pragma: no cover - thin CLI over migrate()
    url = get_settings().database_url
    if not url:
        raise SystemExit("BANK_DATABASE_URL is not set")
    print("applied:", asyncio.run(migrate(url)) or "nothing, up to date")


if __name__ == "__main__":  # pragma: no cover
    main()
