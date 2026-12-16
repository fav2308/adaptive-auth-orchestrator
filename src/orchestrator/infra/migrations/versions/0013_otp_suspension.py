"""Append-only OTP suspension log (rule fine-tuning block 2, step 3; ADR-0027).

A definitive face failure on a profile change suspends OTP for the subject; a passed face, or an
analyst after a manual analysis, restores it. Each change is one row; the latest row per subject
is its state.

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-16
"""

import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "otp_suspension_event",
        sa.Column("suspension_event_id", sa.Uuid, primary_key=True),
        sa.Column("subject_id", sa.String(64), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column(
            "challenge_id",
            sa.Uuid,
            sa.ForeignKey("challenge.challenge_id"),
            nullable=True,
        ),
        sa.Column("reviewer", sa.String(64), nullable=True),
        sa.Column("event_id", sa.Uuid, nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("kind IN ('suspended', 'restored')", name="ck_otp_suspension_kind"),
        # A face challenge or an analyst, never both; an analyst only restores.
        sa.CheckConstraint(
            "(challenge_id IS NULL) <> (reviewer IS NULL) "
            "AND (reviewer IS NULL OR kind = 'restored')",
            name="ck_otp_suspension_cause",
        ),
    )
    op.create_index(
        "ix_otp_suspension_subject", "otp_suspension_event", ["subject_id", "occurred_at"]
    )
    op.execute(
        "CREATE TRIGGER otp_suspension_event_no_update_delete BEFORE UPDATE OR DELETE "
        "ON otp_suspension_event FOR EACH ROW EXECUTE FUNCTION forbid_mutation()"
    )
    op.execute(
        "CREATE TRIGGER otp_suspension_event_no_truncate BEFORE TRUNCATE ON otp_suspension_event "
        "FOR EACH STATEMENT EXECUTE FUNCTION forbid_mutation()"
    )


def downgrade() -> None:
    op.drop_table("otp_suspension_event")
