"""Indexes for the dashboard overview windows (ADR-0046).

Indexes only: rows are never updated, so the append-only triggers are untouched.

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-18
"""

from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_audit_event_type_ts", "audit_event", ["type", "timestamp"])
    op.create_index("ix_cost_event_ts", "cost_event", ["timestamp"])
    op.create_index("ix_review_verdict_decided_at", "review_verdict", ["decided_at"])


def downgrade() -> None:
    op.drop_index("ix_review_verdict_decided_at", table_name="review_verdict")
    op.drop_index("ix_cost_event_ts", table_name="cost_event")
    op.drop_index("ix_audit_event_type_ts", table_name="audit_event")
