"""Intent-oriented SQL repository for agent definitions."""

from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from procuregraph.domain.agents.definition import AgentDefinition
from procuregraph.domain.shared.ids import AgentId
from procuregraph.infrastructure.db import agent_converter
from procuregraph.infrastructure.db.tables import agent_definitions


class SqlAgentsRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._tracked: dict[AgentId, AgentDefinition] = {}

    async def add(self, agent: AgentDefinition) -> None:
        await self._session.execute(
            agent_definitions.insert().values(**agent_converter.from_domain(agent))
        )

    async def get(self, agent_id: AgentId) -> AgentDefinition:
        return await self._get(agent_id, locked=False)

    async def get_for_update(self, agent_id: AgentId) -> AgentDefinition:
        agent = await self._get(agent_id, locked=True)
        self._tracked[agent_id] = agent
        return agent

    async def by_name(self, name: str) -> AgentDefinition | None:
        row = (
            (
                await self._session.execute(
                    select(agent_definitions).where(agent_definitions.c.name == name)
                )
            )
            .mappings()
            .one_or_none()
        )
        return agent_converter.to_domain(row) if row is not None else None

    async def flush(self) -> None:
        for agent in self._tracked.values():
            values = agent_converter.from_domain(agent)
            values.pop("id")
            await self._session.execute(
                update(agent_definitions).where(agent_definitions.c.id == agent.id).values(**values)
            )

    async def _get(self, agent_id: AgentId, *, locked: bool) -> AgentDefinition:
        statement = select(agent_definitions).where(agent_definitions.c.id == agent_id)
        if locked:
            statement = statement.with_for_update()
        row = (await self._session.execute(statement)).mappings().one_or_none()
        if row is None:
            raise KeyError(agent_id)
        return agent_converter.to_domain(row)


__all__ = ["SqlAgentsRepository"]
