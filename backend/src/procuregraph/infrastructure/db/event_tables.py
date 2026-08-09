from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    LargeBinary,
    SmallInteger,
    Table,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from procuregraph.infrastructure.db.schema import metadata

ledger_heads = Table(
    "ledger_heads",
    metadata,
    Column("mission_id", UUID(as_uuid=True), ForeignKey("mandates.id"), primary_key=True),
    Column("last_seq", BigInteger, nullable=False, server_default="0"),
    Column("last_hash", LargeBinary, nullable=False, server_default=text("'\\x'")),
)
mission_narrations = Table(
    "mission_narrations",
    metadata,
    Column("mission_id", UUID(as_uuid=True), ForeignKey("mandates.id"), primary_key=True),
    Column("terminal_event_seq", BigInteger, nullable=False),
    Column("payload", JSONB, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
    CheckConstraint("terminal_event_seq > 0", name="mission_narrations_terminal_seq_check"),
    ForeignKeyConstraint(
        ["mission_id", "terminal_event_seq"],
        ["events.mission_id", "events.seq"],
        name="mission_narrations_terminal_event_fk",
    ),
)
events = Table(
    "events",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("mission_id", UUID(as_uuid=True), ForeignKey("mandates.id"), nullable=False),
    Column("seq", BigInteger, nullable=False),
    Column("type", Text, nullable=False),
    Column("schema_version", SmallInteger, nullable=False, server_default="1"),
    Column("causation_id", Text),
    Column("task_id", UUID(as_uuid=True)),
    Column("payment_id", UUID(as_uuid=True), ForeignKey("payment_proposals.id")),
    Column("trace_id", Text),
    Column("payload", JSONB, nullable=False),
    Column("prev_hash", LargeBinary),
    Column("hash", LargeBinary, nullable=False),
    Column("occurred_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
    UniqueConstraint("mission_id", "seq"),
)
Index("ix_events_payment", events.c.payment_id)
Index(
    "uq_events_mission_causation",
    events.c.mission_id,
    events.c.causation_id,
    unique=True,
    postgresql_where=events.c.causation_id.is_not(None),
)
