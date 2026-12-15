"""Append-only fact tables: cost_event and audit_event.

Revision ID: 0001
Revises:
Create Date: 2026-12-15
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

_MONEY = sa.Numeric(12, 4, asdecimal=True)


def upgrade() -> None:
    op.create_table(
        "cost_event",
        sa.Column("cost_event_id", sa.Uuid, primary_key=True),
        sa.Column("consumer_id", sa.String(64), nullable=False),
        sa.Column("cost_center", sa.String(64), nullable=False),
        sa.Column("business_unit", sa.String(64), nullable=False),
        sa.Column("use_case", sa.String(32), nullable=False),
        sa.Column("category", sa.String(16), nullable=False),
        sa.Column("item", sa.String(64), nullable=False),
        sa.Column("provider", sa.String(64), nullable=False),
        sa.Column("quantity", sa.Integer, nullable=False),
        sa.Column("unit_cost_brl", _MONEY, nullable=False),
        sa.Column("cost_brl", _MONEY, nullable=False),
        sa.Column("price_version", sa.String(32), nullable=False),
        sa.Column("triggered_by_event_id", sa.Uuid, nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_cost_event_triggered_by", "cost_event", ["triggered_by_event_id"])
    op.create_index("ix_cost_event_cost_center_ts", "cost_event", ["cost_center", "timestamp"])

    op.create_table(
        "audit_event",
        sa.Column("sequence", sa.BigInteger, primary_key=True, autoincrement=False),
        sa.Column("audit_id", sa.Uuid, nullable=False, unique=True),
        sa.Column("type", sa.String(64), nullable=False),
        sa.Column("event_id", sa.Uuid, nullable=False),
        sa.Column("payload", JSONB, nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("hash_prev", sa.String(64), nullable=False),
        sa.Column("hash", sa.String(64), nullable=False, unique=True),
    )
    op.create_index("ix_audit_event_event_id", "audit_event", ["event_id"])

    # Append-only enforced by the database itself (CLAUDE.md rule 5).
    op.execute(
        """
        CREATE FUNCTION forbid_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'table % is append-only: % is not allowed', TG_TABLE_NAME, TG_OP;
        END;
        $$
        """
    )
    for table in ("cost_event", "audit_event"):
        op.execute(
            f"CREATE TRIGGER {table}_no_update_delete BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION forbid_mutation()"
        )
        op.execute(
            f"CREATE TRIGGER {table}_no_truncate BEFORE TRUNCATE ON {table} "
            "FOR EACH STATEMENT EXECUTE FUNCTION forbid_mutation()"
        )


def downgrade() -> None:
    op.drop_table("audit_event")
    op.drop_table("cost_event")
    op.execute("DROP FUNCTION forbid_mutation()")
