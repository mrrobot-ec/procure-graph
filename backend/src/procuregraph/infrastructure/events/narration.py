"""Best-effort narrator projection over committed terminal ledger facts."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Literal, Protocol, cast
from uuid import UUID, uuid5

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from procuregraph.application.ports.ledger_queries import LedgerEventReadModel, LedgerQueriesPort
from procuregraph.application.ports.mission_narrator import (
    LedgerNarrationFact,
    MissionNarration,
    MissionNarratorPort,
)
from procuregraph.domain.evidence.hashing import JsonValue
from procuregraph.domain.shared.ids import MissionId
from procuregraph.infrastructure.db.tables import mission_narrations
from procuregraph.infrastructure.events.record import StoredEvent

_PAGE_SIZE = 100
_TERMINAL_TYPES = frozenset(("mission.completed", "mission.failed"))
_LOGGER = logging.getLogger(__name__)


class MissionNarrationStore(Protocol):
    async def get(self, mission_id: MissionId) -> Mapping[str, JsonValue] | None: ...

    async def put_if_absent(
        self,
        mission_id: MissionId,
        terminal_event_seq: int,
        payload: Mapping[str, JsonValue],
    ) -> Mapping[str, JsonValue]: ...


@dataclass(frozen=True, slots=True)
class SqlMissionNarrationStore:
    sessions: async_sessionmaker[AsyncSession]

    async def get(self, mission_id: MissionId) -> Mapping[str, JsonValue] | None:
        async with self.sessions() as session:
            payload = await session.scalar(
                select(mission_narrations.c.payload).where(
                    mission_narrations.c.mission_id == mission_id
                )
            )
        return cast(Mapping[str, JsonValue] | None, payload)

    async def put_if_absent(
        self,
        mission_id: MissionId,
        terminal_event_seq: int,
        payload: Mapping[str, JsonValue],
    ) -> Mapping[str, JsonValue]:
        async with self.sessions() as session:
            await session.execute(
                insert(mission_narrations)
                .values(
                    mission_id=mission_id,
                    terminal_event_seq=terminal_event_seq,
                    payload=dict(payload),
                )
                .on_conflict_do_nothing(index_elements=[mission_narrations.c.mission_id])
            )
            await session.commit()
            stored = await session.scalar(
                select(mission_narrations.c.payload).where(
                    mission_narrations.c.mission_id == mission_id
                )
            )
        return cast(Mapping[str, JsonValue], stored)


@dataclass(frozen=True, slots=True)
class MissionNarrationProjector:
    """Enrich terminal public events; never append model prose to the ledger."""

    ledger: LedgerQueriesPort
    narrator: MissionNarratorPort
    store: MissionNarrationStore

    async def enrich(self, row: StoredEvent) -> StoredEvent:
        if row.event_type not in _TERMINAL_TYPES:
            return row
        mission_id = MissionId(UUID(row.mission_id))
        try:
            payload = await self.store.get(mission_id)
            if payload is None:
                facts = await _ledger_facts(self.ledger, mission_id)
                status: Literal["completed", "failed"] = (
                    "completed" if row.event_type == "mission.completed" else "failed"
                )
                narration = await self.narrator.narrate(status, facts)
                payload = await self.store.put_if_absent(
                    mission_id, row.seq, _narration_payload(narration)
                )
            return replace(row, payload={**row.payload, "narration": dict(payload)})
        except Exception as error:
            # The ledger terminal event is already committed. A read-model failure
            # can only remove optional prose; it cannot alter reconciliation.
            _LOGGER.warning("mission narration unavailable: %s", type(error).__name__)
            return row


async def _ledger_facts(
    ledger: LedgerQueriesPort, mission_id: MissionId
) -> tuple[LedgerNarrationFact, ...]:
    collected: list[LedgerEventReadModel] = []
    after_seq = 0
    while True:
        page = await ledger.events(mission_id, after_seq, _PAGE_SIZE)
        if not page.events:
            break
        collected.extend(event for event in page.events if event.event_type != "mission.narrated")
        after_seq = page.events[-1].seq
        if page.next_seq is None:
            break
    return tuple(_narration_fact(mission_id, event) for event in collected)


def _narration_fact(mission_id: MissionId, event: LedgerEventReadModel) -> LedgerNarrationFact:
    return LedgerNarrationFact(
        event_id=uuid5(UUID(str(mission_id)), f"{event.seq}:{event.event_hash}"),
        event_seq=event.seq,
        occurred_at=event.occurred_at,
        event_type=event.event_type,
        payload=event.payload,
    )


def _narration_payload(narration: MissionNarration) -> dict[str, JsonValue]:
    return {
        "source": "llm_narration_read_model",
        "role": "narrator",
        "prompt_version": narration.prompt_version,
        "system_fingerprint": narration.system_fingerprint,
        "entries": [
            {
                "event_id": str(entry.event_id),
                "event_seq": entry.event_seq,
                "ts": entry.occurred_at.isoformat(),
                "headline": entry.headline,
                "detail": entry.detail,
            }
            for entry in narration.entries
        ],
        "mission_summary": narration.mission_summary,
        "flags": list(narration.flags),
    }


__all__ = ["MissionNarrationProjector", "SqlMissionNarrationStore"]
