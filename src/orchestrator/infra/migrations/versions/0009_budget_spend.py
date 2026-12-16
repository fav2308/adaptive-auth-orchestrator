"""Append-only month-to-date spend per cost center (budget check in O(log n)).

Every journal write that records cost events appends, under the audit-chain lock, the new
month-to-date total of each (cost_center, period) it touched. The budget check reads the
latest total through the index instead of summing the whole month's cost events while every
writer waits on the lock. A (cost_center, period) without a row yet (start of the month, or
spend recorded before this migration) is summed once from cost_event.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-16
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "budget_spend",
        sa.Column("seq", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("cost_center", sa.String(64), nullable=False),
        sa.Column("period", sa.String(7), nullable=False),
        sa.Column("spent_brl", sa.Numeric(12, 4, asdecimal=True), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_budget_spend_latest", "budget_spend", ["cost_center", "period", "seq"])
    op.execute(
        "CREATE TRIGGER budget_spend_no_update_delete BEFORE UPDATE OR DELETE ON budget_spend "
        "FOR EACH ROW EXECUTE FUNCTION forbid_mutation()"
    )
    op.execute(
        "CREATE TRIGGER budget_spend_no_truncate BEFORE TRUNCATE ON budget_spend "
        "FOR EACH STATEMENT EXECUTE FUNCTION forbid_mutation()"
    )


def downgrade() -> None:
    op.drop_table("budget_spend")
