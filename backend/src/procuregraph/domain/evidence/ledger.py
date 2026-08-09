"""EvidenceLedger domain service: append-only, per-mission, hash-chained.

Pure chain math over (mission_id, event, head); serialization and the locked
`ledger_heads` row are Phase 2 infrastructure concerns.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from procuregraph.domain.evidence.envelope import HASH_VERSION, EventDraft, EventEnvelope
from procuregraph.domain.evidence.errors import ChainTamperedError
from procuregraph.domain.evidence.hashing import hash_envelope
from procuregraph.domain.shared.ids import MissionId

EMPTY_HASH = b""


@dataclass(frozen=True)
class LedgerHead:
    """The per-mission chain head: last sequence and last hash."""

    mission_id: MissionId
    last_seq: int = 0
    last_hash: bytes = EMPTY_HASH


@dataclass(frozen=True)
class ChainedEvent:
    """An envelope placed on the chain together with its computed hash."""

    envelope: EventEnvelope
    event_hash: bytes


def append(head: LedgerHead, draft: EventDraft) -> tuple[ChainedEvent, LedgerHead]:
    """Place a draft after the head, returning the chained event and the new head."""
    seq = head.last_seq + 1
    envelope = EventEnvelope(
        hash_version=HASH_VERSION,
        prev_hash=head.last_hash if head.last_seq > 0 else None,
        mission_id=head.mission_id,
        seq=seq,
        event_type=draft.event_type,
        schema_version=draft.schema_version,
        causation_id=draft.causation_id,
        task_id=draft.task_id,
        payment_id=draft.payment_id,
        occurred_at=draft.occurred_at,
        payload=draft.payload,
    )
    event_hash = hash_envelope(envelope)
    return (
        ChainedEvent(envelope=envelope, event_hash=event_hash),
        LedgerHead(mission_id=head.mission_id, last_seq=seq, last_hash=event_hash),
    )


def verify_chain(events: Sequence[ChainedEvent]) -> None:
    """Verify a full mission chain from seq 1; raise ChainTamperedError on any break."""
    previous_hash: bytes | None = None
    for position, event in enumerate(events):
        envelope = event.envelope
        expected_seq = position + 1
        if envelope.seq != expected_seq:
            raise ChainTamperedError(envelope.seq, f"expected seq {expected_seq}")
        if envelope.mission_id != events[0].envelope.mission_id:
            raise ChainTamperedError(envelope.seq, "event belongs to another mission")
        if envelope.prev_hash != previous_hash:
            raise ChainTamperedError(envelope.seq, "prev_hash does not match the prior event")
        if hash_envelope(envelope) != event.event_hash:
            raise ChainTamperedError(envelope.seq, "stored hash does not match the envelope")
        previous_hash = event.event_hash
