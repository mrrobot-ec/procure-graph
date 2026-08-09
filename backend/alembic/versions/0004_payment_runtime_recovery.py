"""Add leased rail recovery and durable reconciliation jobs.

Revision ID: 0004
Revises: 0003
Create Date: 2026-08-05
"""

from __future__ import annotations

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: None = None
depends_on: None = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE rail_operations ADD COLUMN owner UUID;
        ALTER TABLE rail_operations ADD COLUMN lease_expires_at TIMESTAMPTZ;
        ALTER TABLE rail_operations ADD COLUMN recovery_payload JSONB;

        CREATE TABLE reconciliation_jobs (
            attempt_id UUID PRIMARY KEY REFERENCES payment_attempts(id),
            mission_id UUID NOT NULL REFERENCES mandates(id),
            status TEXT NOT NULL DEFAULT 'pending',
            owner UUID,
            lease_expires_at TIMESTAMPTZ,
            attempts INTEGER NOT NULL DEFAULT 0,
            available_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            last_error TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT reconciliation_jobs_status_check
                CHECK (status IN ('pending', 'in_progress', 'completed'))
        );
        CREATE INDEX ix_reconciliation_jobs_ready
            ON reconciliation_jobs (status, available_at);
        ALTER TABLE reconciliation_jobs OWNER TO migrator;
        GRANT SELECT, INSERT, UPDATE, DELETE ON reconciliation_jobs TO app_rw;

        UPDATE rail_operations
           SET owner = md5(id::TEXT)::UUID,
               lease_expires_at = CASE
                   WHEN status IN ('in_progress', 'prepared', 'unknown') THEN now()
                   ELSE NULL
               END;
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE reconciliation_jobs")
    op.execute("ALTER TABLE rail_operations DROP COLUMN recovery_payload")
    op.execute("ALTER TABLE rail_operations DROP COLUMN lease_expires_at")
    op.execute("ALTER TABLE rail_operations DROP COLUMN owner")
