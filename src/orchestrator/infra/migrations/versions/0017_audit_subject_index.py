"""Index of decisions by subject, for the case history of the review desk (ADR-0044).

An index only: audit rows are never updated, so the append-only triggers are untouched.

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-18
"""

from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE INDEX ix_audit_event_subject ON audit_event "
        "((payload -> 'event' ->> 'subject_id'), sequence) WHERE type = 'decision'"
    )


def downgrade() -> None:
    op.execute("DROP INDEX ix_audit_event_subject")
