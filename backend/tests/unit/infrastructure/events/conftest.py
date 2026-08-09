"""Shared builders for event-stream unit tests."""

from datetime import UTC, datetime

from procuregraph.domain.evidence.hashing import JsonValue
from procuregraph.infrastructure.events.record import StoredEvent

MISSION = "00000000-0000-0000-0000-0000000000e1"
INSTANT = datetime(2026, 8, 4, 12, 0, 0, tzinfo=UTC)


def stored_event(
    seq: int = 1,
    event_type: str = "pool.allocated",
    payload: dict[str, JsonValue] | None = None,
    *,
    mission_id: str = MISSION,
    trace_id: str | None = "trace-1",
) -> StoredEvent:
    return StoredEvent(
        id=seq,
        mission_id=mission_id,
        seq=seq,
        event_type=event_type,
        schema_version=1,
        causation_id=None,
        task_id=None,
        payment_id=None,
        trace_id=trace_id,
        payload=payload if payload is not None else {"pool_key": "purchase", "amount_minor": 500},
        prev_hash=None if seq == 1 else b"\x01" * 32,
        event_hash=bytes.fromhex(f"{seq:02x}") * 32,
        occurred_at=INSTANT,
    )
