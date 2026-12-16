"""Append-only agent runs and proposals (Phase 3 step 7, ADR-0019).

A run is written once, when it ends, with its proposals and an ``agent_run`` audit entry in
the same transaction. Both tables hold masked data only and never the prompt or answer text.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-16
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

_MONEY = sa.Numeric(12, 4, asdecimal=True)
_TABLES = ("agent_run", "agent_proposal")


def upgrade() -> None:
    op.create_table(
        "agent_run",
        sa.Column("run_id", sa.Uuid, primary_key=True),
        sa.Column("agent", sa.String(64), nullable=False),
        sa.Column("agent_version", sa.String(32), nullable=False),
        sa.Column("consumer_id", sa.String(64), nullable=False),
        sa.Column("cost_center", sa.String(64), nullable=False),
        sa.Column("business_unit", sa.String(64), nullable=False),
        sa.Column("use_case", sa.String(32), nullable=False),
        sa.Column("trigger", sa.String(16), nullable=False),
        sa.Column("requested_by", sa.String(64), nullable=False),
        sa.Column("subject_ref", sa.String(128), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("error", sa.String(300), nullable=True),
        sa.Column("budget", JSONB, nullable=False),
        sa.Column("usage", JSONB, nullable=False),
        sa.Column("cost_brl", _MONEY, nullable=False),
        sa.Column("steps", JSONB, nullable=False),
    )
    op.create_index("ix_agent_run_agent_finished", "agent_run", ["agent", "finished_at"])
    op.create_index("ix_agent_run_finished", "agent_run", ["finished_at"])
    op.create_table(
        "agent_proposal",
        sa.Column("proposal_id", sa.Uuid, primary_key=True),
        sa.Column("run_id", sa.Uuid, sa.ForeignKey("agent_run.run_id"), nullable=False),
        sa.Column("agent", sa.String(64), nullable=False),
        sa.Column("kind", sa.String(64), nullable=False),
        sa.Column("subject_ref", sa.String(128), nullable=True),
        sa.Column("summary", sa.String(4000), nullable=False),
        sa.Column("payload", JSONB, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_agent_proposal_run", "agent_proposal", ["run_id"])
    op.create_index("ix_agent_proposal_kind_created", "agent_proposal", ["kind", "created_at"])
    for table in _TABLES:
        op.execute(
            f"CREATE TRIGGER {table}_no_update_delete BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION forbid_mutation()"
        )
        op.execute(
            f"CREATE TRIGGER {table}_no_truncate BEFORE TRUNCATE ON {table} "
            "FOR EACH STATEMENT EXECUTE FUNCTION forbid_mutation()"
        )


def downgrade() -> None:
    op.drop_table("agent_proposal")
    op.drop_table("agent_run")
