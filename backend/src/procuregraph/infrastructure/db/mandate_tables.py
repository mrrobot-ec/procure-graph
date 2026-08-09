from sqlalchemy import (
    BigInteger,
    Boolean,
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

mandates = Table(
    "mandates",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("status", Text, nullable=False),
    Column("raw_prompt", Text, nullable=False),
    Column("compiled", JSONB),
    Column("quality_target_bp", Integer),
    Column("deadline_seconds", Integer),
    Column("budget_minor", BigInteger, nullable=False),
    Column("currency", String(3), nullable=False, server_default="USD"),
    Column("attack_simulation_enabled", Boolean, nullable=False, server_default="false"),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
)

procurement_tasks = Table(
    "procurement_tasks",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("mission_id", UUID(as_uuid=True), ForeignKey("mandates.id"), nullable=False),
    Column("kind", Text, nullable=False),
    Column("provider_id", Text),
    Column("status", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
    UniqueConstraint("id", "mission_id"),
)

evidence_plans = Table(
    "evidence_plans",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column(
        "mission_id", UUID(as_uuid=True), ForeignKey("mandates.id"), nullable=False, unique=True
    ),
    Column("decision", Text, nullable=False),
    Column("rationale", JSONB, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
)

selection_decisions = Table(
    "selection_decisions",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column(
        "mission_id", UUID(as_uuid=True), ForeignKey("mandates.id"), nullable=False, unique=True
    ),
    Column("offer_id", UUID(as_uuid=True), nullable=False),
    Column("scoring_policy_version", Text, nullable=False),
    Column("scoring_policy_hash", Text, nullable=False),
    Column("term_breakdown", JSONB, nullable=False),
    Column("decided_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
)

outcome_verifications = Table(
    "outcome_verifications",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("mission_id", UUID(as_uuid=True), ForeignKey("mandates.id"), nullable=False),
    Column("task_id", UUID(as_uuid=True), nullable=False),
    Column("attempt_id", UUID(as_uuid=True), nullable=False),
    Column("quality_bp", Integer, nullable=False),
    Column("elapsed_ms", Integer, nullable=False),
    Column("verdict", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
)
