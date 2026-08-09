"""Intent-oriented SQL repository for mandates."""

from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from procuregraph.domain.mandate.mandate import Mandate
from procuregraph.domain.shared.ids import MissionId
from procuregraph.infrastructure.db import mandate_converter
from procuregraph.infrastructure.db.tables import mandates


class SqlMandatesRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._tracked: dict[MissionId, Mandate] = {}

    async def add(self, mandate: Mandate) -> None:
        await self._session.execute(
            mandates.insert().values(**mandate_converter.from_domain(mandate))
        )

    async def get(self, mission_id: MissionId) -> Mandate | None:
        row = (
            (await self._session.execute(select(mandates).where(mandates.c.id == mission_id)))
            .mappings()
            .one_or_none()
        )
        return mandate_converter.to_domain(row) if row is not None else None

    async def get_for_update(self, mission_id: MissionId) -> Mandate:
        row = (
            (
                await self._session.execute(
                    select(mandates).where(mandates.c.id == mission_id).with_for_update()
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise KeyError(mission_id)
        mandate = mandate_converter.to_domain(row)
        self._tracked[mission_id] = mandate
        return mandate

    async def flush(self) -> None:
        for mandate in self._tracked.values():
            values = mandate_converter.from_domain(mandate)
            values.pop("id")
            await self._session.execute(
                update(mandates).where(mandates.c.id == mandate.id).values(**values)
            )


__all__ = ["SqlMandatesRepository"]
