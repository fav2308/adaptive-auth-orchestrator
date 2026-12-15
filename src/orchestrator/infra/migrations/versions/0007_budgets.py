"""Budgets: over_budget flag on cost events and append-only budget alerts.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-15
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # A new column with a default touches no existing row (no UPDATE trigger fires):
    # events written before budgets existed read as not over budget.
    op.add_column(
        "cost_event",
        sa.Column("over_budget", sa.Boolean, nullable=False, server_default=sa.false()),
    )
    op.create_table(
        "budget_alert",
        sa.Column("alert_id", sa.Uuid, primary_key=True),
        sa.Column("cost_center", sa.String(64), nullable=False),
        sa.Column("period", sa.String(7), nullable=False),
        sa.Column("threshold_pct", sa.SmallInteger, nullable=False),
        sa.Column("budget_brl", sa.Numeric(12, 4, asdecimal=True), nullable=False),
        sa.Column("spent_brl", sa.Numeric(12, 4, asdecimal=True), nullable=False),
        sa.Column("triggered_by_event_id", sa.Uuid, nullable=False),
        sa.Column("raised_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("cost_center", "period", "threshold_pct", name="uq_budget_alert_once"),
    )
    op.execute(
        "CREATE TRIGGER budget_alert_no_update_delete BEFORE UPDATE OR DELETE ON budget_alert "
        "FOR EACH ROW EXECUTE FUNCTION forbid_mutation()"
    )
    op.execute(
        "CREATE TRIGGER budget_alert_no_truncate BEFORE TRUNCATE ON budget_alert "
        "FOR EACH STATEMENT EXECUTE FUNCTION forbid_mutation()"
    )


def downgrade() -> None:
    op.drop_table("budget_alert")
    op.drop_column("cost_event", "over_budget")
