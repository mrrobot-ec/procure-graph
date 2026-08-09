"""Per-mission FOR UPDATE ledger appender using the domain hash chain."""

from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from procuregraph.domain.evidence.envelope import EventDraft
from procuregraph.domain.evidence.ledger import ChainedEvent, LedgerHead, append
from procuregraph.domain.shared.ids import MissionId
from procuregraph.infrastructure.db import event_converter
from procuregraph.infrastructure.db.tables import events, ledger_heads


class SqlLedgerHeadRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def head(self, mission_id: MissionId) -> LedgerHead:
        row = (
            (
                await self._session.execute(
                    select(ledger_heads).where(ledger_heads.c.mission_id == mission_id)
                )
            )
            .mappings()
            .one_or_none()
        )
        return event_converter.head_to_domain(row) if row is not None else LedgerHead(mission_id)

    async def append(self, mission_id: MissionId, draft: EventDraft) -> ChainedEvent:
        await self._session.execute(
            insert(ledger_heads)
            .values(mission_id=mission_id, last_seq=0, last_hash=b"")
            .on_conflict_do_nothing(index_elements=[ledger_heads.c.mission_id])
        )
        row = (
            (
                await self._session.execute(
                    select(ledger_heads)
                    .where(ledger_heads.c.mission_id == mission_id)
                    .with_for_update()
                )
            )
            .mappings()
            .one()
        )
        if draft.causation_id is not None:
            existing = (
                (
                    await self._session.execute(
                        select(events).where(
                            events.c.mission_id == mission_id,
                            events.c.causation_id == draft.causation_id,
                        )
                    )
                )
                .mappings()
                .one_or_none()
            )
            if existing is not None:
                return event_converter.to_domain(existing)
        chained, next_head = append(event_converter.head_to_domain(row), draft)
        await self._session.execute(events.insert().values(**event_converter.from_domain(chained)))
        await self._session.execute(
            update(ledger_heads)
            .where(ledger_heads.c.mission_id == mission_id)
            .values(last_seq=next_head.last_seq, last_hash=next_head.last_hash)
        )
        return chained


__all__ = ["SqlLedgerHeadRepository"]
