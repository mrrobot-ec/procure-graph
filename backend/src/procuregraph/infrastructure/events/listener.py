"""PostgresListener: the process's ONE dedicated LISTEN connection (ADR-001).

NOTIFY payloads carry only the event id (the ~8000-byte payload limit is never
in play); the broadcaster reads the row itself. The connection is autocommit so
notifications deliver as they commit.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import psycopg
from psycopg import sql

from procuregraph.infrastructure.events.config import EVENTS_CHANNEL

if TYPE_CHECKING:
    from collections.abc import AsyncIterator


@dataclass
class PostgresListener:
    """Owns the dedicated LISTEN connection; yields notified event ids until it dies."""

    dsn: str
    channel: str = EVENTS_CHANNEL
    backend_pid: int | None = None

    async def notifications(self) -> AsyncIterator[int]:
        """Connect, LISTEN, and yield event ids; the caller handles reconnects."""
        connection = await psycopg.AsyncConnection.connect(self.dsn, autocommit=True)
        try:
            self.backend_pid = connection.info.backend_pid
            await connection.execute(sql.SQL("LISTEN {}").format(sql.Identifier(self.channel)))
            async for notification in connection.notifies():
                yield int(notification.payload)
        finally:
            await connection.close()
