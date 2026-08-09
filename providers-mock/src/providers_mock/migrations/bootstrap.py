"""Idempotent bootstrap for the provider replay table and its narrow grants."""

from __future__ import annotations

import re

import asyncpg  # type: ignore[import-untyped]  # adapter dependency has no PEP 561 marker

_SQLALCHEMY_DRIVER = re.compile(r"^postgresql\+[^:]+://")

_DDL = """
CREATE TABLE IF NOT EXISTS x402_replay (
    scope TEXT NOT NULL,
    payment_id TEXT NOT NULL,
    request_hash TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('in_progress', 'completed')),
    response JSONB,
    PRIMARY KEY (scope, payment_id),
    CHECK (
        (status = 'in_progress' AND response IS NULL)
        OR (status = 'completed' AND response IS NOT NULL)
    )
);

REVOKE ALL PRIVILEGES ON TABLE x402_replay FROM app_rw;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE x402_replay TO app_rw;
"""


def asyncpg_dsn(dsn: str) -> str:
    """Strip any SQLAlchemy driver marker before giving the URL to asyncpg."""
    return _SQLALCHEMY_DRIVER.sub("postgresql://", dsn)


async def migrate(dsn: str) -> None:
    """Create the replay table as the migrator and grant app_rw only row DML."""
    connection = await asyncpg.connect(asyncpg_dsn(dsn))
    try:
        async with connection.transaction():
            await connection.execute(_DDL)
    finally:
        await connection.close()
