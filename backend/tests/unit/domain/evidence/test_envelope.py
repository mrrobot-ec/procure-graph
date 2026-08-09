"""EventDraft and EventEnvelope structural invariants."""

from datetime import datetime

import pytest

from procuregraph.domain.evidence.envelope import EventDraft, EventEnvelope
from procuregraph.domain.evidence.errors import InvalidEnvelopeError
from tests.unit.domain.evidence.conftest import INSTANT, MISSION, draft


class TestEventDraft:
    def test_a_valid_draft_holds_its_fact(self) -> None:
        event = draft()
        assert event.event_type == "mandate_compiled"
        assert event.schema_version == 1

    def test_an_empty_type_is_rejected(self) -> None:
        with pytest.raises(InvalidEnvelopeError):
            draft(event_type="")

    def test_a_naive_timestamp_is_rejected(self) -> None:
        with pytest.raises(InvalidEnvelopeError):
            draft(occurred_at=datetime(2026, 8, 4, 12, 0, 0))  # noqa: DTZ001 - the case under test

    def test_a_non_positive_schema_version_is_rejected(self) -> None:
        with pytest.raises(InvalidEnvelopeError):
            EventDraft(
                event_type="mandate_compiled",
                occurred_at=INSTANT,
                payload={},
                schema_version=0,
            )


class TestEventEnvelope:
    def make(self, seq: int = 1, prev_hash: bytes | None = None) -> EventEnvelope:
        return EventEnvelope(
            hash_version=1,
            prev_hash=prev_hash,
            mission_id=MISSION,
            seq=seq,
            event_type="mandate_compiled",
            schema_version=1,
            causation_id=None,
            task_id=None,
            payment_id=None,
            occurred_at=INSTANT,
            payload={},
        )

    def test_the_first_event_has_no_prev_hash(self) -> None:
        assert self.make(seq=1, prev_hash=None).prev_hash is None

    def test_later_events_require_a_prev_hash(self) -> None:
        assert self.make(seq=2, prev_hash=b"\x01").prev_hash == b"\x01"

    def test_a_first_event_with_a_prev_hash_is_rejected(self) -> None:
        with pytest.raises(InvalidEnvelopeError):
            self.make(seq=1, prev_hash=b"\x01")

    def test_a_later_event_without_a_prev_hash_is_rejected(self) -> None:
        with pytest.raises(InvalidEnvelopeError):
            self.make(seq=2, prev_hash=None)

    def test_a_non_positive_seq_is_rejected(self) -> None:
        with pytest.raises(InvalidEnvelopeError):
            self.make(seq=0, prev_hash=None)
