"""Intent-oriented SQL repository for audition evidence."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from procuregraph.application.ports.records import AuditionEvidence
from procuregraph.domain.shared.ids import MissionId
from procuregraph.infrastructure.db import audition_converter
from procuregraph.infrastructure.db.tables import auditions


class SqlAuditionsRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, evidence: AuditionEvidence) -> None:
        await self._session.execute(
            auditions.insert().values(**audition_converter.from_domain(evidence))
        )

    async def for_mission(self, mission_id: MissionId) -> tuple[AuditionEvidence, ...]:
        rows = (
            (
                await self._session.execute(
                    select(auditions)
                    .where(auditions.c.mission_id == mission_id)
                    .order_by(auditions.c.created_at, auditions.c.id)
                )
            )
            .mappings()
            .all()
        )
        return tuple(audition_converter.to_domain(row) for row in rows)


__all__ = ["SqlAuditionsRepository"]
