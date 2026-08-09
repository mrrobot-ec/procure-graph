"""Add replay-safe event causation and a non-ledger narration read model.

Revision ID: 0006
Revises: 0005
Create Date: 2026-08-08
"""

from __future__ import annotations

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: None = None
depends_on: None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE UNIQUE INDEX uq_events_mission_causation
            ON events (mission_id, causation_id)
            WHERE causation_id IS NOT NULL;

        CREATE TABLE mission_narrations (
            mission_id UUID PRIMARY KEY REFERENCES mandates(id),
            terminal_event_seq BIGINT NOT NULL,
            payload JSONB NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT mission_narrations_terminal_seq_check
                CHECK (terminal_event_seq > 0),
            CONSTRAINT mission_narrations_terminal_event_fk
                FOREIGN KEY (mission_id, terminal_event_seq)
                REFERENCES events(mission_id, seq)
        );
        ALTER TABLE mission_narrations OWNER TO migrator;
        GRANT SELECT, INSERT ON mission_narrations TO app_rw;
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE mission_narrations")
    op.execute("DROP INDEX uq_events_mission_causation")
