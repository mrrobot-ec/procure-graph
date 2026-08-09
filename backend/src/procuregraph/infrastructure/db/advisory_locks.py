"""PostgresMissionLocks: the real single-flight lock design/01 §6 specifies.

`pg_try_advisory_xact_lock` is acquire-or-refuse and releases when the holding
transaction ends — including when the process dies, which is exactly why it is
the right primitive here: a crashed worker must not leave a mission wedged. The
transaction is held open for the WHOLE run, so this connection is dedicated to
the lock and never used for the mission's own writes (that would tie the lock's
lifetime to an unrelated statement's success).

An in-process `set` cannot do this: two API workers would each believe they hold
the mission (wave-3 finding 17).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Final

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

_TRY_LOCK: Final = text("SELECT pg_try_advisory_xact_lock(:key) AS acquired")


class PostgresMissionLocks:
    """MissionLockPort over `pg_try_advisory_xact_lock`, one connection per hold."""

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    @asynccontextmanager
    async def hold(self, key: int) -> AsyncIterator[bool]:
        """Yield True only to the caller that won the lock; release on exit."""
        async with self._engine.connect() as connection, connection.begin():
            acquired = bool((await connection.execute(_TRY_LOCK, {"key": key})).scalar_one())
            yield acquired


__all__ = ["PostgresMissionLocks"]
