"""Add explicit live Rain rollback and proof operation types.

Revision ID: 0008
Revises: 0007
Create Date: 2026-08-08
"""

from __future__ import annotations

from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: None = None
depends_on: None = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE rail_operations
            DROP CONSTRAINT rail_operations_operation_type_check;
        ALTER TABLE rail_operations
            ADD CONSTRAINT rail_operations_operation_type_check CHECK (operation_type IN
                ('issue_card','freeze_card','retire_card','submit_payment',
                 'confirm_settlement','reverse_payment','refund_payment',
                 'probe_authorization'));
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DELETE FROM rail_operations
         WHERE operation_type IN ('reverse_payment','refund_payment','probe_authorization');
        ALTER TABLE rail_operations
            DROP CONSTRAINT rail_operations_operation_type_check;
        ALTER TABLE rail_operations
            ADD CONSTRAINT rail_operations_operation_type_check CHECK (operation_type IN
                ('issue_card','freeze_card','retire_card','submit_payment',
                 'confirm_settlement'));
        """
    )
