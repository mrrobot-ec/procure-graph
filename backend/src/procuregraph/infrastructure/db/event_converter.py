"""Anti-corruption conversion for hash-chained evidence events."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import cast
from uuid import UUID

from procuregraph.domain.evidence.envelope import EventEnvelope
from procuregraph.domain.evidence.hashing import JsonValue
from procuregraph.domain.evidence.ledger import ChainedEvent, LedgerHead
from procuregraph.domain.shared.ids import MissionId, PaymentId, TaskId
from procuregraph.infrastructure.db.row_types import PersistenceRow


def head_to_domain(row: PersistenceRow) -> LedgerHead:
    return LedgerHead(
        mission_id=MissionId(cast(UUID, row["mission_id"])),
        last_seq=cast(int, row["last_seq"]),
        last_hash=bytes(cast(bytes, row["last_hash"])),
    )


def from_domain(event: ChainedEvent) -> dict[str, object]:
    envelope = event.envelope
    return {
        "mission_id": envelope.mission_id,
        "seq": envelope.seq,
        "type": envelope.event_type,
        "schema_version": envelope.schema_version,
        "causation_id": envelope.causation_id,
        "task_id": envelope.task_id,
        "payment_id": envelope.payment_id,
        "payload": dict(envelope.payload),
        "prev_hash": envelope.prev_hash,
        "hash": event.event_hash,
        "occurred_at": envelope.occurred_at,
    }


def to_domain(row: PersistenceRow) -> ChainedEvent:
    task = cast(UUID | None, row["task_id"])
    payment = cast(UUID | None, row["payment_id"])
    return ChainedEvent(
        envelope=EventEnvelope(
            hash_version=1,
            prev_hash=cast(bytes | None, row["prev_hash"]),
            mission_id=MissionId(cast(UUID, row["mission_id"])),
            seq=cast(int, row["seq"]),
            event_type=cast(str, row["type"]),
            schema_version=cast(int, row["schema_version"]),
            causation_id=cast(str | None, row["causation_id"]),
            task_id=TaskId(task) if task is not None else None,
            payment_id=PaymentId(payment) if payment is not None else None,
            occurred_at=cast(datetime, row["occurred_at"]),
            payload=cast(Mapping[str, JsonValue], row["payload"]),
        ),
        event_hash=cast(bytes, row["hash"]),
    )


__all__ = ["from_domain", "head_to_domain", "to_domain"]
