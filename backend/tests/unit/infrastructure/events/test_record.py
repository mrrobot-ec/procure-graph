"""StoredEvent.from_row: driver rows normalize to typed fields."""

from datetime import UTC, datetime
from uuid import UUID

from procuregraph.infrastructure.events.record import StoredEvent

INSTANT = datetime(2026, 8, 4, 12, 0, 0, tzinfo=UTC)


def row(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "id": 7,
        "mission_id": UUID(int=0xE1),
        "seq": 3,
        "type": "pool.allocated",
        "schema_version": 1,
        "causation_id": "cause-1",
        "task_id": UUID(int=0x20),
        "payment_id": UUID(int=0x77),
        "trace_id": "trace-1",
        "payload": {"amount_minor": 500},
        "prev_hash": memoryview(b"\x01" * 32),
        "hash": memoryview(b"\x02" * 32),
        "occurred_at": INSTANT,
    }
    base.update(overrides)
    return base


def test_driver_types_normalize_to_typed_fields() -> None:
    event = StoredEvent.from_row(row())
    assert event.id == 7
    assert event.mission_id == str(UUID(int=0xE1))
    assert event.seq == 3
    assert event.event_type == "pool.allocated"
    assert event.task_id == str(UUID(int=0x20))
    assert event.payment_id == str(UUID(int=0x77))
    assert event.payload == {"amount_minor": 500}
    assert event.prev_hash == b"\x01" * 32
    assert event.event_hash == b"\x02" * 32
    assert event.occurred_at == INSTANT


def test_nullable_columns_stay_none() -> None:
    event = StoredEvent.from_row(
        row(task_id=None, payment_id=None, prev_hash=None, causation_id=None, trace_id=None)
    )
    assert event.task_id is None
    assert event.payment_id is None
    assert event.prev_hash is None
    assert event.causation_id is None
    assert event.trace_id is None
