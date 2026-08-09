from procuregraph.domain.evidence.envelope import EventDraft
from procuregraph.domain.evidence.ledger import LedgerHead, append
from procuregraph.infrastructure.db import event_converter
from tests.unit.infrastructure.db.conftest import NOW, mandate, proposal


def test_head_and_event_round_trip_with_optional_links() -> None:
    mission_id = mandate().id
    head = LedgerHead(mission_id)
    first, next_head = append(
        head,
        EventDraft("mission.test", NOW, {"amount_minor": 5}),
    )
    assert (
        event_converter.head_to_domain(
            {
                "mission_id": mission_id,
                "last_seq": next_head.last_seq,
                "last_hash": next_head.last_hash,
            }
        )
        == next_head
    )
    assert event_converter.to_domain(event_converter.from_domain(first)) == first

    linked, _ = append(
        next_head,
        EventDraft(
            "payment.test",
            NOW,
            {},
            causation_id="cause",
            task_id=proposal().task_id,
            payment_id=proposal().id,
        ),
    )
    assert event_converter.to_domain(event_converter.from_domain(linked)) == linked
