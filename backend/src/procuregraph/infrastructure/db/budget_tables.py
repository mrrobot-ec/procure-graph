from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    SmallInteger,
    String,
    Table,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID

from procuregraph.infrastructure.db.schema import metadata

budget_pools = Table(
    "budget_pools",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("mission_id", UUID(as_uuid=True), ForeignKey("mandates.id"), nullable=False),
    Column("pool_key", Text, nullable=False),
    Column("kind", Text, nullable=False),
    Column("parent_id", UUID(as_uuid=True)),
    Column("allocated_minor", BigInteger, nullable=False),
    Column("currency", String(3), nullable=False, server_default="USD"),
    UniqueConstraint("mission_id", "pool_key"),
    UniqueConstraint("id", "mission_id"),
    ForeignKeyConstraint(
        ["parent_id", "mission_id"], ["budget_pools.id", "budget_pools.mission_id"]
    ),
)
accounts = Table(
    "accounts",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("mission_id", UUID(as_uuid=True), ForeignKey("mandates.id"), nullable=False),
    Column("pool_id", UUID(as_uuid=True)),
    Column("kind", Text, nullable=False),
    Column("currency", String(3), nullable=False, server_default="USD"),
    UniqueConstraint("id", "mission_id"),
    ForeignKeyConstraint(["pool_id", "mission_id"], ["budget_pools.id", "budget_pools.mission_id"]),
)
journals = Table(
    "journals",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("mission_id", UUID(as_uuid=True), ForeignKey("mandates.id"), nullable=False),
    Column("reason", Text, nullable=False),
    Column("proposal_id", UUID(as_uuid=True)),
    Column("idempotency_key", Text, nullable=False, unique=True),
    Column("currency", String(3), nullable=False, server_default="USD"),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
)
journal_lines = Table(
    "journal_lines",
    metadata,
    Column("journal_id", BigInteger, ForeignKey("journals.id"), primary_key=True),
    Column("line_no", SmallInteger, primary_key=True),
    Column("account_id", UUID(as_uuid=True), ForeignKey("accounts.id"), nullable=False),
    Column("direction", Text, nullable=False),
    Column("amount_minor", BigInteger, nullable=False),
)
Index("ix_accounts_mission", accounts.c.mission_id)
Index("ix_budget_pools_mission", budget_pools.c.mission_id)
Index("ix_journal_lines_account", journal_lines.c.account_id)
Index("ix_journals_mission", journals.c.mission_id)
