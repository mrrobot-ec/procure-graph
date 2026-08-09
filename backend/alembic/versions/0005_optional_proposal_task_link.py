"""Represent an unlinked proposal without fabricating a procurement task."""

from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.alter_column(
        "payment_proposals",
        "task_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=True,
    )


def downgrade() -> None:
    op.alter_column(
        "payment_proposals",
        "task_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=False,
    )
