"""Persist bounded provider parse inputs behind checkpoint-safe IDs.

Revision ID: 0007
Revises: 0006
Create Date: 2026-08-08
"""

from __future__ import annotations

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: None = None
depends_on: None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE provider_response_artifacts (
            id UUID PRIMARY KEY,
            attempt_id UUID NOT NULL UNIQUE REFERENCES payment_attempts(id),
            external_ref TEXT NOT NULL,
            payload JSONB NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT provider_response_artifacts_payload_size_check
                CHECK (octet_length(payload::text) <= 65536)
        );
        CREATE TRIGGER provider_response_artifacts_no_update
            BEFORE UPDATE OR DELETE ON provider_response_artifacts
            FOR EACH ROW EXECUTE FUNCTION forbid_mutation();
        ALTER TABLE provider_response_artifacts OWNER TO migrator;
        GRANT SELECT, INSERT ON provider_response_artifacts TO app_rw;
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE provider_response_artifacts")
