"""Append-only customer identity links: the CPF sealed, with its blind index (ADR-0051).

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-19
"""

import sqlalchemy as sa
from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "customer_identity",
        sa.Column("event_id", sa.Uuid, primary_key=True),
        sa.Column("consumer_id", sa.String(64), nullable=False),
        sa.Column("subject_id", sa.String(64), nullable=False),
        sa.Column("cpf_index", sa.String(64), nullable=False),
        sa.Column("key_id", sa.String(64), nullable=False),
        sa.Column("cpf_sealed", sa.LargeBinary, nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("cpf_index ~ '^[0-9a-f]{64}$'", name="ck_customer_identity_index"),
    )
    op.create_index("ix_customer_identity_index", "customer_identity", ["cpf_index", "recorded_at"])
    op.create_index(
        "ix_customer_identity_subject",
        "customer_identity",
        ["consumer_id", "subject_id", "recorded_at"],
    )
    op.execute(
        "CREATE TRIGGER customer_identity_no_update_delete BEFORE UPDATE OR DELETE ON "
        "customer_identity FOR EACH ROW EXECUTE FUNCTION forbid_mutation()"
    )
    op.execute(
        "CREATE TRIGGER customer_identity_no_truncate BEFORE TRUNCATE ON customer_identity "
        "FOR EACH STATEMENT EXECUTE FUNCTION forbid_mutation()"
    )


def downgrade() -> None:
    op.drop_table("customer_identity")
