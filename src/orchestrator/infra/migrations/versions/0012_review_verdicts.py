"""Append-only verdicts of manual reviews (Phase 3 step 9, ADR-0021).

One verdict per decision (UNIQUE decision_audit_id), written with a ``review_verdict`` audit
entry in one transaction. A partial index lets the queue find manual_review decisions.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-16
"""

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "review_verdict",
        sa.Column("verdict_id", sa.Uuid, primary_key=True),
        sa.Column("event_id", sa.Uuid, nullable=False),
        sa.Column("decision_audit_id", sa.Uuid, nullable=False, unique=True),
        sa.Column("consumer_id", sa.String(64), nullable=False),
        sa.Column("verdict", sa.String(16), nullable=False),
        sa.Column("reviewer", sa.String(64), nullable=False),
        sa.Column("notes", sa.String(1000), nullable=True),
        sa.Column(
            "opinion_proposal_id",
            sa.Uuid,
            sa.ForeignKey("agent_proposal.proposal_id"),
            nullable=True,
        ),
        sa.Column("agent_recommendation", sa.String(16), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_review_verdict_event", "review_verdict", ["event_id"])
    op.execute(
        "CREATE INDEX ix_audit_event_manual_review ON audit_event (sequence) "
        "WHERE type = 'decision' AND payload -> 'decision' ->> 'outcome' = 'manual_review'"
    )
    op.execute(
        "CREATE TRIGGER review_verdict_no_update_delete BEFORE UPDATE OR DELETE ON review_verdict "
        "FOR EACH ROW EXECUTE FUNCTION forbid_mutation()"
    )
    op.execute(
        "CREATE TRIGGER review_verdict_no_truncate BEFORE TRUNCATE ON review_verdict "
        "FOR EACH STATEMENT EXECUTE FUNCTION forbid_mutation()"
    )


def downgrade() -> None:
    op.execute("DROP INDEX ix_audit_event_manual_review")
    op.drop_table("review_verdict")
