from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from procuregraph.infrastructure.db.schema import metadata

providers = Table(
    "providers",
    metadata,
    Column("id", Text, primary_key=True),
    Column("name", Text, nullable=False),
    Column("rail", Text, nullable=False),
    Column("category", Text, nullable=False),
    Column("endpoint_url", Text, nullable=False),
    Column("trial_endpoint_url", Text),
)
provider_offers = Table(
    "provider_offers",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("mission_id", UUID(as_uuid=True), ForeignKey("mandates.id"), nullable=False),
    Column("provider_id", Text, ForeignKey("providers.id"), nullable=False),
    Column("price_minor", BigInteger, nullable=False),
    Column("currency", String(3), nullable=False, server_default="USD"),
    Column("pricing_model", Text, nullable=False),
    Column("claimed_quality_bp", Integer),
    Column("merchant_id", Text, nullable=False),
    Column("merchant_name", Text, nullable=False),
    Column("terms", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("version", Integer, nullable=False, server_default="1"),
    Column("expires_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
    UniqueConstraint("mission_id", "provider_id", "version"),
    UniqueConstraint("id", "mission_id"),
)
auditions = Table(
    "auditions",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("mission_id", UUID(as_uuid=True), ForeignKey("mandates.id"), nullable=False),
    Column("task_id", UUID(as_uuid=True), nullable=False),
    Column("provider_id", Text, ForeignKey("providers.id"), nullable=False),
    Column("offer_id", UUID(as_uuid=True)),
    Column("attempt_id", UUID(as_uuid=True)),
    Column("evidence_class", Text, nullable=False),
    Column("quality_bp", Integer, nullable=False),
    Column("latency_ms", Integer, nullable=False),
    Column("cost_minor", BigInteger, nullable=False),
    Column("raw_samples", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
)
Index("ix_provider_offers_mission", provider_offers.c.mission_id)
