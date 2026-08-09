"""Committed ledger row read model shared by event consumers."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

from procuregraph.domain.evidence.hashing import JsonValue


@dataclass(frozen=True)
class StoredEvent:
    id: int
    mission_id: str
    seq: int
    event_type: str
    schema_version: int
    causation_id: str | None
    task_id: str | None
    payment_id: str | None
    trace_id: str | None
    payload: Mapping[str, JsonValue]
    prev_hash: bytes | None
    event_hash: bytes
    occurred_at: datetime
