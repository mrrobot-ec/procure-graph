from datetime import UTC, datetime
from uuid import uuid4

from procuregraph.domain.evidence.envelope import EventDraft
from procuregraph.domain.evidence.ledger import LedgerHead, append
from procuregraph.domain.shared.ids import MissionId, PaymentId, TaskId
from procuregraph.infrastructure.db import event_converter
from procuregraph.infrastructure.db.queries.ledger_queries import SqlLedgerQueries

from .conftest import FakeSession, FakeSessions

NOW = datetime(2026, 8, 4, 12, tzinfo=UTC)


def _event_rows(mission_id):
    first, head = append(
        LedgerHead(MissionId(mission_id)),
        EventDraft("mission.started", NOW, {"budget_minor": 1800}),
    )
    second, _ = append(
        head,
        EventDraft(
            "payment.confirmed",
            NOW,
            {"amount_minor": 500},
            causation_id="cause-2",
            task_id=TaskId(uuid4()),
            payment_id=PaymentId(uuid4()),
        ),
    )
    rows = [event_converter.from_domain(event) | {"trace_id": None} for event in (first, second)]
    rows[1]["trace_id"] = "trace-2"
    return rows


async def test_events_pages_and_maps_optional_fields() -> None:
    mission_id = uuid4()
    rows = _event_rows(mission_id)
    paged = SqlLedgerQueries(FakeSessions(FakeSession(results=[rows])))
    page = await paged.events(MissionId(mission_id), after_seq=0, limit=1)
    assert (page.events[0].seq, page.events[0].previous_hash, page.next_seq) == (1, None, 2)
    assert page.events[0].task_id is None

    final = SqlLedgerQueries(FakeSessions(FakeSession(results=[[rows[1]]])))
    page = await final.events(MissionId(mission_id), after_seq=1, limit=2)
    assert page.next_seq is None
    assert page.events[0].task_id is not None
    assert page.events[0].payment_id is not None
    assert page.events[0].previous_hash == rows[1]["prev_hash"].hex()
    assert page.events[0].trace_id == "trace-2"


async def test_summary_missing_and_valid_projection() -> None:
    mission_id = uuid4()
    missing = SqlLedgerQueries(FakeSessions(FakeSession(scalars=[None])))
    assert await missing.summary(MissionId(mission_id)) is None

    rows = _event_rows(mission_id)
    session = FakeSession(
        scalars=[mission_id],
        results=[
            rows,
            [
                {
                    "confirmed_attempts": 1,
                    "unresolved_attempts": 2,
                    "mismatched_attempts": 0,
                }
            ],
            [
                {"pool_id": uuid4(), "kind": "available", "balance_minor": 600},
                {"pool_id": uuid4(), "kind": "reserved", "balance_minor": 200},
                {"pool_id": None, "kind": "funding", "balance_minor": -800},
            ],
            [{"reserved_minor": 300, "committed_minor": 100, "released_minor": 50}],
        ],
    )
    summary = await SqlLedgerQueries(FakeSessions(session)).summary(MissionId(mission_id))
    assert summary is not None
    assert summary.chain_valid is True
    assert summary.reconciliation.confirmed_attempts == 1
    assert summary.journal.allocated_minor == 800
    assert summary.journal.released_minor == 50
    sql = " ".join(str(statement) for statement in session.statements)
    assert all(name in sql for name in ("procurement_tasks", "provider_offers", "payment_receipts"))


async def test_summary_marks_tampered_chain_invalid() -> None:
    mission_id = uuid4()
    rows = _event_rows(mission_id)
    rows[0]["hash"] = bytes(32)
    session = FakeSession(
        scalars=[mission_id],
        results=[
            rows,
            [{"confirmed_attempts": 0, "unresolved_attempts": 0, "mismatched_attempts": 0}],
            [],
            [{"reserved_minor": 0, "committed_minor": 0, "released_minor": 0}],
        ],
    )
    summary = await SqlLedgerQueries(FakeSessions(session)).summary(MissionId(mission_id))
    assert summary is not None
    assert summary.chain_valid is False
