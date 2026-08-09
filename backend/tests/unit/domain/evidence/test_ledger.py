"""EvidenceLedger append/verify_chain — including the Hypothesis tamper property:
any mutation of a valid chain breaks verification."""

import dataclasses
from uuid import UUID

import pytest
from hypothesis import given
from hypothesis import strategies as st

from procuregraph.domain.evidence.envelope import EventDraft
from procuregraph.domain.evidence.errors import ChainTamperedError
from procuregraph.domain.evidence.ledger import (
    ChainedEvent,
    LedgerHead,
    append,
    verify_chain,
)
from procuregraph.domain.shared.ids import MissionId
from tests.unit.domain.evidence.conftest import INSTANT, MISSION, draft

OTHER_MISSION = MissionId(UUID("00000000-0000-0000-0000-0000000000d2"))


def build_chain(drafts: list[EventDraft]) -> list[ChainedEvent]:
    head = LedgerHead(mission_id=MISSION)
    events: list[ChainedEvent] = []
    for event_draft in drafts:
        event, head = append(head, event_draft)
        events.append(event)
    return events


class TestAppend:
    def test_the_first_event_starts_the_chain_at_seq_one(self) -> None:
        event, head = append(LedgerHead(mission_id=MISSION), draft())
        assert event.envelope.seq == 1
        assert event.envelope.prev_hash is None
        assert head.last_seq == 1
        assert head.last_hash == event.event_hash

    def test_every_append_links_to_the_previous_hash(self) -> None:
        first, head = append(LedgerHead(mission_id=MISSION), draft())
        second, head = append(head, draft(event_type="pools_funded"))
        assert second.envelope.seq == 2
        assert second.envelope.prev_hash == first.event_hash
        assert head.last_seq == 2

    def test_the_draft_facts_are_carried_verbatim(self) -> None:
        event, _ = append(LedgerHead(mission_id=MISSION), draft(payload={"x": 1}))
        assert event.envelope.event_type == "mandate_compiled"
        assert event.envelope.payload == {"x": 1}
        assert event.envelope.mission_id == MISSION


class TestVerifyChain:
    def test_an_empty_chain_verifies(self) -> None:
        verify_chain([])

    def test_a_well_formed_chain_verifies(self) -> None:
        verify_chain(build_chain([draft(), draft(event_type="pools_funded")]))

    def test_a_payload_mutation_is_detected(self) -> None:
        events = build_chain([draft(), draft()])
        tampered = dataclasses.replace(events[0].envelope, payload={"budget_minor": 9999})
        events[0] = ChainedEvent(envelope=tampered, event_hash=events[0].event_hash)
        with pytest.raises(ChainTamperedError) as exc:
            verify_chain(events)
        assert exc.value.seq == 1
        assert "stored hash" in exc.value.problem

    def test_a_dropped_event_is_detected(self) -> None:
        events = build_chain([draft(), draft(), draft()])
        with pytest.raises(ChainTamperedError):
            verify_chain([events[0], events[2]])

    def test_a_reordered_chain_is_detected(self) -> None:
        events = build_chain([draft(), draft(event_type="pools_funded")])
        with pytest.raises(ChainTamperedError):
            verify_chain([events[1], events[0]])

    def test_a_foreign_mission_event_is_detected(self) -> None:
        events = build_chain([draft(), draft()])
        foreign, _ = append(
            LedgerHead(mission_id=OTHER_MISSION, last_seq=1, last_hash=events[0].event_hash),
            draft(),
        )
        with pytest.raises(ChainTamperedError) as exc:
            verify_chain([events[0], foreign])
        assert exc.value.problem == "event belongs to another mission"

    def test_a_forged_prev_hash_is_detected(self) -> None:
        events = build_chain([draft(), draft()])
        forged_envelope = dataclasses.replace(events[1].envelope, prev_hash=b"\x00" * 32)
        events[1] = ChainedEvent(envelope=forged_envelope, event_hash=events[1].event_hash)
        with pytest.raises(ChainTamperedError) as exc:
            verify_chain(events)
        assert "prev_hash" in exc.value.problem


event_types = st.sampled_from(["mandate_compiled", "pools_funded", "payment_settled"])
payloads = st.dictionaries(
    st.text(min_size=1, max_size=6), st.integers() | st.text(max_size=8), max_size=3
)
draft_lists = st.lists(
    st.builds(
        lambda event_type, payload: EventDraft(
            event_type=event_type, occurred_at=INSTANT, payload=payload
        ),
        event_type=event_types,
        payload=payloads,
    ),
    min_size=1,
    max_size=5,
)


class TestTamperProperty:
    @given(drafts=draft_lists)
    def test_any_honest_chain_verifies(self, drafts: list[EventDraft]) -> None:
        verify_chain(build_chain(drafts))

    @given(drafts=draft_lists, data=st.data())
    def test_any_mutation_breaks_verification(
        self, drafts: list[EventDraft], data: st.DataObject
    ) -> None:
        events = build_chain(drafts)
        position = data.draw(st.integers(min_value=0, max_value=len(events) - 1), label="position")
        mutation = data.draw(st.sampled_from(["payload", "seq", "hash", "type"]), label="mutation")
        target = events[position]
        if mutation == "payload":
            envelope = dataclasses.replace(
                target.envelope,
                payload={**dict(target.envelope.payload), "forged_marker_key": 1},
            )
            events[position] = ChainedEvent(envelope, target.event_hash)
        elif mutation == "seq":
            envelope = dataclasses.replace(
                target.envelope,
                seq=target.envelope.seq + 1,
                prev_hash=target.envelope.prev_hash if target.envelope.seq > 1 else b"\x00",
            )
            events[position] = ChainedEvent(envelope, target.event_hash)
        elif mutation == "hash":
            flipped = bytes([target.event_hash[0] ^ 0xFF]) + target.event_hash[1:]
            events[position] = ChainedEvent(target.envelope, flipped)
        else:
            envelope = dataclasses.replace(target.envelope, event_type="forged_event")
            events[position] = ChainedEvent(envelope, target.event_hash)
        with pytest.raises(ChainTamperedError):
            verify_chain(events)
