"""EventReader: replay and wake-up reads over the append-only events table."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, Protocol

from sqlalchemy import text

from procuregraph.infrastructure.events.record import StoredEvent

if TYPE_CHECKING:
    from sqlalchemy import TextClause
    from sqlalchemy.ext.asyncio import AsyncEngine


class EventEnricher(Protocol):
    async def enrich(self, row: StoredEvent) -> StoredEvent: ...


_COLUMNS: Final = (
    "id, mission_id, seq, type, schema_version, causation_id, task_id,"
    " payment_id, trace_id, payload, prev_hash, hash, occurred_at"
)
_BY_ID: Final = text(f"SELECT {_COLUMNS} FROM events WHERE id = :event_id")  # noqa: S608 — column list is a module constant, no user input
_RANGE: Final = text(
    f"SELECT {_COLUMNS} FROM events"  # noqa: S608 — column list is a module constant, no user input
    " WHERE mission_id = :mission_id AND seq > :after_seq ORDER BY seq"
)
_BOUNDED_RANGE: Final = text(
    f"SELECT {_COLUMNS} FROM events"  # noqa: S608 — column list is a module constant, no user input
    " WHERE mission_id = :mission_id AND seq > :after_seq AND seq <= :up_to_seq ORDER BY seq"
)
_HEADS: Final = text("SELECT mission_id, last_seq FROM ledger_heads")


def range_query(
    mission_id: str, after_seq: int, up_to_seq: int | None
) -> tuple[TextClause, dict[str, object]]:
    """Pick the bounded or open-ended range statement and its parameters."""
    if up_to_seq is None:
        return _RANGE, {"mission_id": mission_id, "after_seq": after_seq}
    return _BOUNDED_RANGE, {
        "mission_id": mission_id,
        "after_seq": after_seq,
        "up_to_seq": up_to_seq,
    }


@dataclass(frozen=True)
class EventReader:
    """Read-only event queries the SSE replay and broadcaster recovery depend on."""

    _engine: AsyncEngine
    _enricher: EventEnricher | None = None

    async def by_id(self, event_id: int) -> StoredEvent | None:
        """Fetch one committed row by its NOTIFY payload id."""
        async with self._engine.connect() as connection:
            row = (
                (await connection.execute(_BY_ID, {"event_id": event_id})).mappings().one_or_none()
            )
        return StoredEvent.from_row(row) if row is not None else None

    async def for_mission(
        self, mission_id: str, after_seq: int, up_to_seq: int | None = None
    ) -> tuple[StoredEvent, ...]:
        """Fetch the mission's rows after a seq (optionally bounded), in seq order."""
        statement, parameters = range_query(mission_id, after_seq, up_to_seq)
        async with self._engine.connect() as connection:
            rows = (await connection.execute(statement, parameters)).mappings().all()
        stored = tuple(StoredEvent.from_row(row) for row in rows)
        if self._enricher is None:
            return stored
        return tuple([await self._enricher.enrich(row) for row in stored])

    async def heads(self) -> dict[str, int]:
        """Snapshot committed ledger heads: mission id → last committed seq."""
        async with self._engine.connect() as connection:
            rows = (await connection.execute(_HEADS)).all()
        return {str(row.mission_id): int(row.last_seq) for row in rows}
