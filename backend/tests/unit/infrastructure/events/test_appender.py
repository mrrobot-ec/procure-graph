"""Appender parameter flattening; the locked transaction is integration-covered."""

from datetime import UTC, datetime
from uuid import UUID

from procuregraph.domain.evidence.envelope import EventDraft
from procuregraph.domain.evidence.hashing import canonical_json
from procuregraph.domain.evidence.ledger import LedgerHead, append
from procuregraph.domain.shared.ids import MissionId, PaymentId, TaskId
from procuregraph.infrastructure.events.appender import event_row_parameters

MISSION = MissionId(UUID(int=0xE1))
INSTANT = datetime(2026, 8, 4, 12, 0, 0, tzinfo=UTC)


def test_a_first_event_flattens_with_null_linkage_and_null_prev_hash() -> None:
    chained, head = append(
        LedgerHead(mission_id=MISSION),
        EventDraft(event_type="pool.allocated", occurred_at=INSTANT, payload={"a": 1}),
    )
    parameters = event_row_parameters(chained, trace_id=None)
    assert parameters == {
        "mission_id": str(MISSION),
        "seq": 1,
        "type": "pool.allocated",
        "schema_version": 1,
        "causation_id": None,
        "task_id": None,
        "payment_id": None,
        "trace_id": None,
        "payload": canonical_json({"a": 1}),
        "prev_hash": None,
        "hash": chained.event_hash,
        "occurred_at": INSTANT,
    }
    assert head.last_seq == 1
    assert head.last_hash == chained.event_hash


def test_a_chained_event_flattens_ids_and_prev_hash() -> None:
    first, head = append(
        LedgerHead(mission_id=MISSION),
        EventDraft(event_type="pool.allocated", occurred_at=INSTANT, payload={}),
    )
    chained, _ = append(
        head,
        EventDraft(
            event_type="payment.settled",
            occurred_at=INSTANT,
            payload={"amount_minor": 500},
            causation_id="cause-1",
            task_id=TaskId(UUID(int=0x20)),
            payment_id=PaymentId(UUID(int=0x77)),
        ),
    )
    parameters = event_row_parameters(chained, trace_id="trace-9")
    assert parameters["seq"] == 2
    assert parameters["causation_id"] == "cause-1"
    assert parameters["task_id"] == str(UUID(int=0x20))
    assert parameters["payment_id"] == str(UUID(int=0x77))
    assert parameters["trace_id"] == "trace-9"
    assert parameters["prev_hash"] == first.event_hash
