"""Narrator projects committed facts into a separate optional read model."""

from dataclasses import dataclass, field
from uuid import UUID

from procuregraph.application.ports.ledger_queries import LedgerEventPage, LedgerEventReadModel
from procuregraph.application.ports.mission_narrator import (
    LedgerNarrationFact,
    MissionNarration,
    NarratedLedgerEntry,
)
from procuregraph.domain.shared.ids import MissionId
from procuregraph.infrastructure.events.narration import (
    MissionNarrationProjector,
    SqlMissionNarrationStore,
)
from tests.unit.infrastructure.db.queries.conftest import FakeSession, FakeSessions
from tests.unit.infrastructure.events.conftest import INSTANT, MISSION, stored_event


@dataclass
class Ledger:
    pages: list[LedgerEventPage]
    calls: list[int] = field(default_factory=list)

    async def events(self, mission_id, after_seq: int, limit: int) -> LedgerEventPage:
        assert mission_id == MissionId(UUID(MISSION))
        assert limit == 100
        self.calls.append(after_seq)
        return self.pages.pop(0)

    async def summary(self, mission_id):
        raise AssertionError(f"summary should not be called for {mission_id}")


@dataclass
class Narrator:
    error: Exception | None = None
    calls: list[tuple[str, tuple[LedgerNarrationFact, ...]]] = field(default_factory=list)

    async def narrate(self, status: str, events) -> MissionNarration:
        facts = tuple(events)
        self.calls.append((status, facts))
        if self.error is not None:
            raise self.error
        return MissionNarration(
            entries=tuple(
                NarratedLedgerEntry(
                    fact.event_id,
                    fact.event_seq,
                    fact.occurred_at,
                    f"Headline {fact.event_seq}",
                    f"Detail {fact.event_type}",
                )
                for fact in facts
            ),
            mission_summary="The committed facts record a terminal mission.",
            flags=(),
            prompt_version="narrator-v4",
            system_fingerprint="fp-live",
        )


@dataclass
class Store:
    payload: dict | None = None
    puts: list[tuple[MissionId, int, dict]] = field(default_factory=list)

    async def get(self, mission_id):
        assert mission_id == MissionId(UUID(MISSION))
        return self.payload

    async def put_if_absent(self, mission_id, terminal_event_seq: int, payload):
        saved = dict(payload)
        self.puts.append((mission_id, terminal_event_seq, saved))
        self.payload = saved
        return saved


def ledger_event(seq: int, event_type: str) -> LedgerEventReadModel:
    return LedgerEventReadModel(
        mission_id=MissionId(UUID(MISSION)),
        seq=seq,
        event_type=event_type,
        schema_version=1,
        occurred_at=INSTANT,
        payload={"status": "completed"},
        event_hash=f"{seq:02x}" * 32,
        previous_hash=None,
    )


async def test_nonterminal_events_bypass_the_narration_read_model() -> None:
    ledger = Ledger([])
    narrator = Narrator()
    store = Store()
    row = stored_event(event_type="payment.settled")

    enriched = await MissionNarrationProjector(ledger, narrator, store).enrich(row)

    assert enriched is row
    assert narrator.calls == []


async def test_existing_read_model_enriches_terminal_projection_without_an_llm_call() -> None:
    payload = {"source": "llm_narration_read_model", "entries": []}
    store = Store(payload)
    narrator = Narrator()
    row = stored_event(event_type="mission.completed", payload={"status": "completed"})

    enriched = await MissionNarrationProjector(Ledger([]), narrator, store).enrich(row)

    assert enriched.payload == {"status": "completed", "narration": payload}
    assert narrator.calls == []


async def test_terminal_fact_is_narrated_from_paged_ledger_and_stored_outside_it() -> None:
    pages = [
        LedgerEventPage(
            (ledger_event(1, "mission.started"), ledger_event(2, "mission.narrated")), 3
        ),
        LedgerEventPage((ledger_event(3, "mission.completed"),), None),
    ]
    ledger = Ledger(pages)
    narrator = Narrator()
    store = Store()
    terminal = stored_event(seq=3, event_type="mission.completed", payload={"status": "completed"})

    enriched = await MissionNarrationProjector(ledger, narrator, store).enrich(terminal)

    assert ledger.calls == [0, 2]
    assert narrator.calls[0][0] == "completed"
    assert [fact.event_type for fact in narrator.calls[0][1]] == [
        "mission.started",
        "mission.completed",
    ]
    assert narrator.calls[0][1][0].event_id == UUID("63860cf5-378d-5050-ae99-77a29b58d07c")
    assert store.puts[0][1] == 3
    narration = enriched.payload["narration"]
    assert isinstance(narration, dict)
    assert narration["source"] == "llm_narration_read_model"
    assert narration["prompt_version"] == "narrator-v4"
    assert narration["entries"][0]["headline"] == "Headline 1"  # type: ignore[index]


async def test_failed_terminal_uses_failed_status_and_empty_page_ends_collection() -> None:
    ledger = Ledger([LedgerEventPage((), None)])
    narrator = Narrator()
    terminal = stored_event(event_type="mission.failed", payload={"status": "failed"})

    enriched = await MissionNarrationProjector(ledger, narrator, Store()).enrich(terminal)

    assert narrator.calls == [("failed", ())]
    assert "narration" in enriched.payload


async def test_narration_failure_leaves_the_committed_terminal_event_unchanged() -> None:
    terminal = stored_event(event_type="mission.completed", payload={"status": "completed"})
    projector = MissionNarrationProjector(
        Ledger([LedgerEventPage((ledger_event(1, "mission.completed"),), None)]),
        Narrator(ConnectionError("offline")),
        Store(),
    )

    assert await projector.enrich(terminal) is terminal


class CommittingSession(FakeSession):
    commits: int = 0

    async def commit(self) -> None:
        self.commits += 1


async def test_sql_store_reads_and_inserts_the_write_once_projection() -> None:
    payload = {"source": "llm_narration_read_model"}
    read_session = FakeSession(scalars=(payload,))
    assert (
        await SqlMissionNarrationStore(FakeSessions(read_session)).get(MissionId(UUID(MISSION)))
        == payload
    )

    write_session = CommittingSession(results=([],), scalars=(payload,))
    stored = await SqlMissionNarrationStore(FakeSessions(write_session)).put_if_absent(
        MissionId(UUID(MISSION)), 7, payload
    )

    assert stored == payload
    assert write_session.commits == 1
    assert len(write_session.statements) == 2
