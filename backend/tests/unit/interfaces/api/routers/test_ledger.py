"""Paged ledger and demo-verification HTTP queries."""

from datetime import UTC, datetime
from uuid import UUID

from procuregraph.application.ports.ledger_queries import (
    JournalReadModel,
    LedgerEventPage,
    LedgerEventReadModel,
    LedgerSummaryReadModel,
    ReconciliationReadModel,
)
from procuregraph.domain.shared.ids import MissionId
from procuregraph.interfaces.api.routers.ledger import router

from .conftest import client_for

MISSION = UUID("11111111-1111-4111-8111-111111111111")


class FakeLedger:
    def __init__(self) -> None:
        self.summary_value: LedgerSummaryReadModel | None = LedgerSummaryReadModel(
            MissionId(MISSION),
            True,
            ReconciliationReadModel(1, 0, 0),
            JournalReadModel(2_000, 1_200, 1_200, 0),
        )
        self.requests = []

    async def events(self, mission_id, after_seq: int, limit: int):
        self.requests.append((mission_id, after_seq, limit))
        event = LedgerEventReadModel(
            MissionId(MISSION),
            2,
            "payment_settled",
            1,
            datetime(2026, 8, 8, tzinfo=UTC),
            {"amount_minor": 1_200},
            "ab" * 32,
            "cd" * 32,
        )
        return LedgerEventPage((event,), 3)

    async def summary(self, _mission_id):
        return self.summary_value


async def test_paged_events_and_summary_power_demo_verification() -> None:
    ledger = FakeLedger()
    client = client_for(router, ledger_queries=ledger)
    async with client:
        events = await client.get(
            f"/ledger/missions/{MISSION}/events", params={"after_seq": 1, "limit": 20}
        )
        summary = await client.get(f"/ledger/missions/{MISSION}/summary")
    assert events.json()["events"][0]["payload"]["amount_minor"] == 1_200
    assert events.json()["next_seq"] == 3
    assert ledger.requests[0][1:] == (1, 20)
    assert summary.json()["journal"]["committed_minor"] == 1_200


async def test_missing_summary_and_invalid_page_share_error_envelopes() -> None:
    ledger = FakeLedger()
    ledger.summary_value = None
    client = client_for(router, ledger_queries=ledger)
    async with client:
        missing = await client.get(f"/ledger/missions/{MISSION}/summary")
        invalid = await client.get(f"/ledger/missions/{MISSION}/events", params={"limit": 0})
    assert missing.status_code == 404
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "validation_error"
