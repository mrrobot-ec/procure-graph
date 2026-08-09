"""Alembic environment: async engine, URL from MIGRATOR_DATABASE_URL only.

The schema is hand-written DDL (design/02 rev 4 is the single authoritative
schema), so there is no autogenerate metadata — migrations are authored, never
generated.
"""

from __future__ import annotations

import asyncio
import os

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config


def _database_url() -> str:
    url = os.environ.get("MIGRATOR_DATABASE_URL")
    if not url:
        raise RuntimeError(
            "MIGRATOR_DATABASE_URL must be set (migrator-role DSN, e.g. "
            "postgresql+psycopg://migrator:...@host:5432/procuregraph)"
        )
    return url


def run_migrations_offline() -> None:
    """Emit SQL to stdout without a live connection ('alembic upgrade --sql')."""
    context.configure(
        url=_database_url(),
        target_metadata=None,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=None)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    engine = async_engine_from_config(
        {"sqlalchemy.url": _database_url()},
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with engine.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await engine.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
