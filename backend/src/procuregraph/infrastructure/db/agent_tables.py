from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from procuregraph.infrastructure.db.schema import metadata

agent_definitions = Table(
    "agent_definitions",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("name", Text, nullable=False, unique=True),
    Column("description", Text, nullable=False),
    Column("rules", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("status", Text, nullable=False),
    Column("active_prompt_version_id", UUID(as_uuid=True)),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
)
prompt_versions = Table(
    "prompt_versions",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("agent_id", UUID(as_uuid=True), ForeignKey("agent_definitions.id"), nullable=False),
    Column("version", Integer, nullable=False),
    Column("content", Text, nullable=False),
    Column("content_hash", Text, nullable=False),
    Column("boilerplate_hash", Text, nullable=False),
    Column("langfuse_prompt_ref", Text),
    Column("eval_report", JSONB),
    Column("gated_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
    UniqueConstraint("agent_id", "version"),
    UniqueConstraint("agent_id", "id"),
)
spend_grants = Table(
    "spend_grants",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("agent_id", UUID(as_uuid=True), ForeignKey("agent_definitions.id"), nullable=False),
    Column("mission_id", UUID(as_uuid=True), ForeignKey("mandates.id")),
    Column("max_per_task_minor", BigInteger, nullable=False),
    Column("max_total_minor", BigInteger),
    Column("currency", String(3), nullable=False, server_default="USD"),
    Column("granted_by", Text, nullable=False),
    Column("revoked_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
)
grant_reservations = Table(
    "grant_reservations",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("grant_id", UUID(as_uuid=True), ForeignKey("spend_grants.id"), nullable=False),
    Column(
        "proposal_id",
        UUID(as_uuid=True),
        ForeignKey("payment_proposals.id"),
        nullable=False,
        unique=True,
    ),
    Column("amount_minor", BigInteger, nullable=False),
    Column("status", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
)
