"""StoredEvent: one committed row of the append-only events table."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from procuregraph.application.ports.stored_events import StoredEvent as StoredEventReadModel


class StoredEvent(StoredEventReadModel):
    """A committed ledger event row, as read back from PostgreSQL."""

    @classmethod
    def from_row(cls, row: Mapping[Any, Any]) -> StoredEvent:
        # Any is confined to this DB adapter boundary: SQLAlchemy RowMapping keys
        # are not plain str, and driver rows carry UUID, memoryview, and JSONB
        # values that this method normalizes to typed fields.
        prev_hash = row["prev_hash"]
        return cls(
            id=int(row["id"]),
            mission_id=str(row["mission_id"]),
            seq=int(row["seq"]),
            event_type=str(row["type"]),
            schema_version=int(row["schema_version"]),
            causation_id=row["causation_id"],
            task_id=str(row["task_id"]) if row["task_id"] is not None else None,
            payment_id=str(row["payment_id"]) if row["payment_id"] is not None else None,
            trace_id=row["trace_id"],
            payload=dict(row["payload"]),
            prev_hash=bytes(prev_hash) if prev_hash is not None else None,
            event_hash=bytes(row["hash"]),
            occurred_at=row["occurred_at"],
        )
