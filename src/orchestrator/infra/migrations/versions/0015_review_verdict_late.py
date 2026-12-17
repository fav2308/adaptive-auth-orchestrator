"""A verdict recorded after its case's deadline is marked late (ADR-0034, decision D).

Not null with a default: verdicts recorded before this revision had no deadline, so none was
late. Adding a column does not touch existing rows; the table stays append-only.

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-17
"""

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "review_verdict",
        sa.Column("late", sa.Boolean, nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("review_verdict", "late")
