"""Provider call of each factor attempt: provider, status and latency (ADR-0030).

Nullable: fallbacks call no provider, and attempts recorded before this revision have none.
Adding columns does not touch existing rows; the table stays append-only.

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-17
"""

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("factor_attempt", sa.Column("provider", sa.String(64), nullable=True))
    op.add_column("factor_attempt", sa.Column("provider_status", sa.String(16), nullable=True))
    op.add_column("factor_attempt", sa.Column("latency_ms", sa.Integer, nullable=True))
    op.create_check_constraint(
        "ck_factor_attempt_provider_call",
        "factor_attempt",
        "(provider IS NULL) = (provider_status IS NULL) "
        "AND (provider IS NULL) = (latency_ms IS NULL) "
        "AND (provider_status IS NULL OR provider_status IN ('ok', 'timeout', 'error')) "
        "AND (latency_ms IS NULL OR latency_ms >= 0)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_factor_attempt_provider_call", "factor_attempt", type_="check")
    op.drop_column("factor_attempt", "latency_ms")
    op.drop_column("factor_attempt", "provider_status")
    op.drop_column("factor_attempt", "provider")
