"""Event envelope VOs: the draft an appender submits and the chained envelope."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING

from procuregraph.domain.evidence.errors import InvalidEnvelopeError
from procuregraph.domain.shared.ids import MissionId, PaymentId, TaskId

if TYPE_CHECKING:
    from procuregraph.domain.evidence.hashing import JsonValue

HASH_VERSION = 1


@dataclass(frozen=True)
class EventDraft:
    """What a use case submits for appending: the fact, before chain placement."""

    event_type: str
    occurred_at: datetime
    payload: Mapping[str, JsonValue]
    schema_version: int = 1
    causation_id: str | None = None
    task_id: TaskId | None = None
    payment_id: PaymentId | None = None

    def __post_init__(self) -> None:
        if not self.event_type:
            raise InvalidEnvelopeError("events require a non-empty type")
        if self.schema_version < 1:
            raise InvalidEnvelopeError(f"schema_version must be >= 1, got {self.schema_version}")
        if self.occurred_at.tzinfo is None:
            raise InvalidEnvelopeError("occurred_at must be timezone-aware")


@dataclass(frozen=True)
class EventEnvelope:
    """The full hash input of design/02 §8: a draft placed at a chain position."""

    hash_version: int
    prev_hash: bytes | None
    mission_id: MissionId
    seq: int
    event_type: str
    schema_version: int
    causation_id: str | None
    task_id: TaskId | None
    payment_id: PaymentId | None
    occurred_at: datetime
    payload: Mapping[str, JsonValue]

    def __post_init__(self) -> None:
        if self.seq < 1:
            raise InvalidEnvelopeError(f"seq must be >= 1, got {self.seq}")
        if (self.seq == 1) != (self.prev_hash is None):
            raise InvalidEnvelopeError("only the first event has no prev_hash")
