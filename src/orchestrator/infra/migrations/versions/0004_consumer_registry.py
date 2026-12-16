"""Append-only, versioned consumer registry.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-15
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "consumer_version",
        sa.Column("consumer_id", sa.String(64), primary_key=True),
        sa.Column("version", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("cost_center", sa.String(64), nullable=False),
        sa.Column("business_unit", sa.String(64), nullable=False),
        sa.Column("allowed_use_cases", JSONB, nullable=False),
        sa.Column("monthly_budget_brl", sa.Numeric(12, 4, asdecimal=True), nullable=False),
        sa.Column("active", sa.Boolean, nullable=False),
        sa.Column("policy_overrides", JSONB, nullable=False),
        sa.Column("approved_by", sa.String(64), nullable=False),
        sa.Column("loaded_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.execute(
        "CREATE TRIGGER consumer_version_no_update_delete BEFORE UPDATE OR DELETE "
        "ON consumer_version FOR EACH ROW EXECUTE FUNCTION forbid_mutation()"
    )
    op.execute(
        "CREATE TRIGGER consumer_version_no_truncate BEFORE TRUNCATE ON consumer_version "
        "FOR EACH STATEMENT EXECUTE FUNCTION forbid_mutation()"
    )


def downgrade() -> None:
    op.drop_table("consumer_version")
