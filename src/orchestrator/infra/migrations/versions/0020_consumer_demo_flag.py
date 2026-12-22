"""Consumer registry: the ``demo`` flag of SYNTHETIC demo consumers (ADR-0052).

A new column with a constant default: existing versions read as ``demo = false`` without
any row being rewritten, so the append-only triggers of ``consumer_version`` are untouched.

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-22
"""

import sqlalchemy as sa
from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "consumer_version",
        sa.Column("demo", sa.Boolean, nullable=False, server_default=sa.text("false")),
    )


def downgrade() -> None:
    op.drop_column("consumer_version", "demo")
