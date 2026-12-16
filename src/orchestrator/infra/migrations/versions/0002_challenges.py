"""Append-only challenge and factor_attempt tables.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-15
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "challenge",
        sa.Column("challenge_id", sa.Uuid, primary_key=True),
        sa.Column("event_id", sa.Uuid, nullable=False, unique=True),
        sa.Column("consumer_id", sa.String(64), nullable=False),
        sa.Column("cost_center", sa.String(64), nullable=False),
        sa.Column("business_unit", sa.String(64), nullable=False),
        sa.Column("use_case", sa.String(32), nullable=False),
        sa.Column("subject_id", sa.String(64), nullable=False),
        sa.Column("required_assurance", sa.SmallInteger, nullable=False),
        sa.Column("initial_factor", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("max_attempts", sa.SmallInteger, nullable=False),
        sa.Column("max_dispatches", sa.SmallInteger, nullable=False),
    )
    op.create_index("ix_challenge_consumer_created", "challenge", ["consumer_id", "created_at"])

    op.create_table(
        "factor_attempt",
        sa.Column(
            "challenge_id",
            sa.Uuid,
            sa.ForeignKey("challenge.challenge_id"),
            primary_key=True,
        ),
        sa.Column("seq", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("factor", sa.String(32), nullable=False),
        sa.Column("result", sa.String(32), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("provider_reference", sa.String(64), nullable=True),
    )

    # Same append-only guard as 0001 (forbid_mutation is defined there).
    for table in ("challenge", "factor_attempt"):
        op.execute(
            f"CREATE TRIGGER {table}_no_update_delete BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION forbid_mutation()"
        )
        op.execute(
            f"CREATE TRIGGER {table}_no_truncate BEFORE TRUNCATE ON {table} "
            "FOR EACH STATEMENT EXECUTE FUNCTION forbid_mutation()"
        )


def downgrade() -> None:
    op.drop_table("factor_attempt")
    op.drop_table("challenge")
