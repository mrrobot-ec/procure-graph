"""Mission narration types keep ledger identity separate from interpretation."""

from datetime import UTC, datetime
from uuid import UUID

from procuregraph.application.ports.mission_narrator import (
    LedgerNarrationFact,
    MissionNarration,
    NarratedLedgerEntry,
)


def test_narration_preserves_the_committed_event_identity_and_provenance() -> None:
    occurred_at = datetime(2026, 8, 8, tzinfo=UTC)
    event_id = UUID(int=1)
    fact = LedgerNarrationFact(
        event_id=event_id,
        event_seq=7,
        occurred_at=occurred_at,
        event_type="verification.completed",
        payload={"quality_bp": 9_640},
    )
    entry = NarratedLedgerEntry(
        event_id=event_id,
        event_seq=fact.event_seq,
        occurred_at=occurred_at,
        headline="Outcome verified",
        detail="The recorded quality was 9640 basis points.",
    )
    narration = MissionNarration(
        entries=(entry,),
        mission_summary="The supplied ledger records a completed mission.",
        flags=(),
        prompt_version="narrator-v1",
        system_fingerprint="fp-1",
    )

    assert narration.entries[0].event_id == fact.event_id
    assert narration.entries[0].event_seq == fact.event_seq
    assert narration.prompt_version == "narrator-v1"
