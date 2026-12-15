"""Database schema (SQLAlchemy Core) and engine factory. Fact tables are append-only."""

from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    Index,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

metadata = MetaData()

#: Money is NUMERIC(12,4) BRL (docs/architecture/data-model.md).
_MONEY = Numeric(12, 4, asdecimal=True)

cost_event = Table(
    "cost_event",
    metadata,
    Column("cost_event_id", Uuid, primary_key=True),
    Column("consumer_id", String(64), nullable=False),
    Column("cost_center", String(64), nullable=False),
    Column("business_unit", String(64), nullable=False),
    Column("use_case", String(32), nullable=False),
    Column("category", String(16), nullable=False),
    Column("item", String(64), nullable=False),
    Column("provider", String(64), nullable=False),
    Column("quantity", Integer, nullable=False),
    Column("unit_cost_brl", _MONEY, nullable=False),
    Column("cost_brl", _MONEY, nullable=False),
    Column("price_version", String(32), nullable=False),
    Column("triggered_by_event_id", Uuid, nullable=False),
    Column("timestamp", DateTime(timezone=True), nullable=False),
    Index("ix_cost_event_triggered_by", "triggered_by_event_id"),
    Index("ix_cost_event_cost_center_ts", "cost_center", "timestamp"),
)

audit_event = Table(
    "audit_event",
    metadata,
    Column("sequence", BigInteger, primary_key=True, autoincrement=False),
    Column("audit_id", Uuid, nullable=False, unique=True),
    Column("type", String(64), nullable=False),
    Column("event_id", Uuid, nullable=False),
    Column("payload", JSONB, nullable=False),
    Column("timestamp", DateTime(timezone=True), nullable=False),
    Column("hash_prev", String(64), nullable=False),
    Column("hash", String(64), nullable=False, unique=True),
    Index("ix_audit_event_event_id", "event_id"),
)

APPEND_ONLY_TABLES: tuple[str, ...] = ("cost_event", "audit_event")


def async_url(url: str) -> str:
    """Use the asyncpg driver for a plain ``postgresql://`` URL."""
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+asyncpg://" + url.removeprefix(prefix)
    return url


def create_engine(url: str) -> AsyncEngine:
    return create_async_engine(async_url(url), pool_pre_ping=True)
