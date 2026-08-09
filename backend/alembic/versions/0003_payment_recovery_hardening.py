"""Add leased mission claims and durable attack-simulation state.

Revision ID: 0003
Revises: 0002
Create Date: 2026-08-04
"""

from __future__ import annotations

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: None = None
depends_on: None = None


_CLAIM_LEASES = """
ALTER TABLE idempotency_keys ADD COLUMN owner UUID;
ALTER TABLE idempotency_keys ADD COLUMN lease_expires_at TIMESTAMPTZ;
UPDATE idempotency_keys
   SET owner = md5(scope || ':' || key)::UUID,
       lease_expires_at = CASE
           WHEN status = 'in_progress' THEN updated_at + interval '15 minutes'
           ELSE NULL
       END;
ALTER TABLE idempotency_keys ALTER COLUMN owner SET NOT NULL;
"""


_ATOMIC_FINALIZE = """
ALTER TABLE mandates
    ADD COLUMN attack_simulation_enabled BOOLEAN NOT NULL DEFAULT FALSE;

CREATE OR REPLACE FUNCTION finalize_mission_creation_idempotency()
RETURNS trigger AS $$
BEGIN
    UPDATE idempotency_keys
       SET status = 'completed',
           http_status = 201,
           response = jsonb_build_object(
               'id', NEW.id::TEXT,
               'objective', COALESCE(NEW.compiled->>'objective', NEW.raw_prompt),
               'status', NEW.status,
               'total_budget_minor', NEW.budget_minor,
               'minimum_quality_bp', COALESCE(
                   (NEW.compiled->>'minimum_quality_bp')::INTEGER,
                   NEW.quality_target_bp,
                   0
               ),
               'attack_simulation_enabled', NEW.attack_simulation_enabled
           ),
           lease_expires_at = NULL,
           updated_at = now()
     WHERE scope = 'create_mission'
       AND owner = NEW.id
       AND status = 'in_progress';
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER mission_creation_idempotency_finalized
AFTER INSERT ON mandates
FOR EACH ROW EXECUTE FUNCTION finalize_mission_creation_idempotency();
"""


def upgrade() -> None:
    op.execute(_CLAIM_LEASES)
    op.execute(_ATOMIC_FINALIZE)


def downgrade() -> None:
    op.execute("DROP TRIGGER mission_creation_idempotency_finalized ON mandates")
    op.execute("DROP FUNCTION finalize_mission_creation_idempotency()")
    op.execute("ALTER TABLE mandates DROP COLUMN attack_simulation_enabled")
    op.execute("ALTER TABLE idempotency_keys DROP COLUMN lease_expires_at")
    op.execute("ALTER TABLE idempotency_keys DROP COLUMN owner")
