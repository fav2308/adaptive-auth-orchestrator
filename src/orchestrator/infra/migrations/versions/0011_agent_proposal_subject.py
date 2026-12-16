"""Find the latest proposal about a subject (explanation cache, ADR-0020).

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-16
"""

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_agent_proposal_subject", "agent_proposal", ["subject_ref", "kind", "created_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_agent_proposal_subject", table_name="agent_proposal")
