"""Append-only operator keys (hash only, with a role) and their revocations (ADR-0038).

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-17
"""

import sqlalchemy as sa
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "operator_key",
        sa.Column("key_id", sa.String(16), primary_key=True),
        sa.Column("operator_id", sa.String(64), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("key_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("approved_by", sa.String(64), nullable=False),
        sa.CheckConstraint("role IN ('analyst', 'finops')", name="ck_operator_key_role"),
    )
    op.create_index("ix_operator_key_operator", "operator_key", ["operator_id"])
    op.create_table(
        "operator_key_revocation",
        sa.Column("key_id", sa.String(16), sa.ForeignKey("operator_key.key_id"), primary_key=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_by", sa.String(64), nullable=False),
    )
    for table in ("operator_key", "operator_key_revocation"):
        op.execute(
            f"CREATE TRIGGER {table}_no_update_delete BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION forbid_mutation()"
        )
        op.execute(
            f"CREATE TRIGGER {table}_no_truncate BEFORE TRUNCATE ON {table} "
            "FOR EACH STATEMENT EXECUTE FUNCTION forbid_mutation()"
        )


def downgrade() -> None:
    op.drop_table("operator_key_revocation")
    op.drop_table("operator_key")
