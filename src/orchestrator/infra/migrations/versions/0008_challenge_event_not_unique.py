"""Allow several challenges for one event_id (one per decision, as in Phase 1).

A client may decide the same event again with a new idempotency key (or after its key
expired). Phase 1 records a second decision; with ``challenge.event_id`` UNIQUE a second
``step_up`` failed with an unhandled error after the providers had been called. The column
keeps a plain index for lookups.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-16
"""

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("challenge_event_id_key", "challenge", type_="unique")
    op.create_index("ix_challenge_event_id", "challenge", ["event_id"])


def downgrade() -> None:
    op.drop_index("ix_challenge_event_id", table_name="challenge")
    # Rows are append-only and cannot be removed: once an event has two challenges, the
    # UNIQUE constraint cannot come back, and the table keeps a plain index instead.
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM challenge GROUP BY event_id HAVING count(*) > 1) THEN
                CREATE INDEX ix_challenge_event_id ON challenge (event_id);
            ELSE
                ALTER TABLE challenge
                    ADD CONSTRAINT challenge_event_id_key UNIQUE (event_id);
            END IF;
        END $$;
        """
    )
