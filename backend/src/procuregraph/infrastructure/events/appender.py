"""LedgerEventAppender: the design/02 §2 append recipe (lock head → chain → insert).

Publisher-/test-side helper that inserts well-formed events: it locks the
mission's ledger_heads row FOR UPDATE, places the draft on the chain with the
domain hash, inserts the event row, and advances the head — one transaction,
so concurrent appends serialize and seqs stay gapless.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final
from uuid import UUID

from sqlalchemy import text

from procuregraph.domain.evidence.hashing import canonical_json
from procuregraph.domain.evidence.ledger import LedgerHead, append
from procuregraph.domain.shared.ids import MissionId
from procuregraph.infrastructure.events.record import StoredEvent

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncEngine

    from procuregraph.domain.evidence.envelope import EventDraft
    from procuregraph.domain.evidence.ledger import ChainedEvent

_LOCK_HEAD: Final = text(
    "SELECT last_seq, last_hash FROM ledger_heads WHERE mission_id = :mission_id FOR UPDATE"
)
_INSERT_EVENT: Final = text(
    "INSERT INTO events (mission_id, seq, type, schema_version, causation_id, task_id,"
    " payment_id, trace_id, payload, prev_hash, hash, occurred_at)"
    " VALUES (:mission_id, :seq, :type, :schema_version, :causation_id, :task_id,"
    " :payment_id, :trace_id, CAST(:payload AS JSONB), :prev_hash, :hash, :occurred_at)"
    " RETURNING id, mission_id, seq, type, schema_version, causation_id, task_id,"
    " payment_id, trace_id, payload, prev_hash, hash, occurred_at"
)
_ADVANCE_HEAD: Final = text(
    "UPDATE ledger_heads SET last_seq = :last_seq, last_hash = :last_hash"
    " WHERE mission_id = :mission_id"
)


def event_row_parameters(chained: ChainedEvent, trace_id: str | None) -> dict[str, object]:
    """Flatten a chained envelope into the events-table INSERT parameters."""
    envelope = chained.envelope
    return {
        "mission_id": str(envelope.mission_id),
        "seq": envelope.seq,
        "type": envelope.event_type,
        "schema_version": envelope.schema_version,
        "causation_id": envelope.causation_id,
        "task_id": str(envelope.task_id) if envelope.task_id is not None else None,
        "payment_id": str(envelope.payment_id) if envelope.payment_id is not None else None,
        "trace_id": trace_id,
        "payload": canonical_json(dict(envelope.payload)),
        "prev_hash": envelope.prev_hash,
        "hash": chained.event_hash,
        "occurred_at": envelope.occurred_at,
    }


class LedgerEventAppender:
    """Append one draft to a mission's ledger exactly as the recipe prescribes."""

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def append(
        self, mission_id: str, draft: EventDraft, trace_id: str | None = None
    ) -> StoredEvent:
        """Lock the head, chain the draft with the domain hash, insert, advance."""
        async with self._engine.begin() as connection:
            head_row = (
                (await connection.execute(_LOCK_HEAD, {"mission_id": mission_id})).mappings().one()
            )
            head = LedgerHead(
                mission_id=MissionId(UUID(mission_id)),
                last_seq=int(head_row["last_seq"]),
                last_hash=bytes(head_row["last_hash"]),
            )
            chained, new_head = append(head, draft)
            inserted = (
                (await connection.execute(_INSERT_EVENT, event_row_parameters(chained, trace_id)))
                .mappings()
                .one()
            )
            await connection.execute(
                _ADVANCE_HEAD,
                {
                    "mission_id": mission_id,
                    "last_seq": new_head.last_seq,
                    "last_hash": new_head.last_hash,
                },
            )
        return StoredEvent.from_row(inserted)
