"""PostgreSQL persistence for the labelled mission attack-simulation switch."""

from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from procuregraph.domain.shared.ids import MissionId
from procuregraph.infrastructure.db.tables import mandates


class SqlAttackSimulationSwitch:
    """Store the switch on the mission row so restarts and reads agree."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def set(self, mission_id: MissionId, enabled: bool) -> None:
        async with self._sessions() as session, session.begin():
            await session.execute(
                update(mandates)
                .where(mandates.c.id == mission_id)
                .values(attack_simulation_enabled=enabled)
            )

    async def enabled_for(self, mission_id: MissionId) -> bool:
        async with self._sessions() as session:
            stored = (
                await session.execute(
                    select(mandates.c.attack_simulation_enabled).where(mandates.c.id == mission_id)
                )
            ).scalar_one_or_none()
        return bool(stored)


__all__ = ["SqlAttackSimulationSwitch"]
