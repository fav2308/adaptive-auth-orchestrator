"""Append-only, versioned price catalog.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-15
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "price_entry",
        sa.Column("price_version", sa.String(32), primary_key=True),
        sa.Column("item", sa.String(64), primary_key=True),
        sa.Column("provider", sa.String(64), primary_key=True),
        sa.Column("unit_cost_brl", sa.Numeric(12, 4, asdecimal=True), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("approved_by", sa.String(64), nullable=False),
        sa.Column("loaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("item", "provider", "valid_from", name="uq_price_entry_item_start"),
    )
    op.execute(
        "CREATE TRIGGER price_entry_no_update_delete BEFORE UPDATE OR DELETE ON price_entry "
        "FOR EACH ROW EXECUTE FUNCTION forbid_mutation()"
    )
    op.execute(
        "CREATE TRIGGER price_entry_no_truncate BEFORE TRUNCATE ON price_entry "
        "FOR EACH STATEMENT EXECUTE FUNCTION forbid_mutation()"
    )


def downgrade() -> None:
    op.drop_table("price_entry")
