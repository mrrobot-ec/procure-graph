"""create_agent: a new agent definition with ZERO spend capability."""

from __future__ import annotations

from dataclasses import dataclass

from procuregraph.application.ports.event_publisher import EventPublisher
from procuregraph.application.ports.unit_of_work import UnitOfWorkFactory
from procuregraph.domain.agents.definition import AgentDefinition
from procuregraph.domain.agents.events import AgentCreated
from procuregraph.domain.shared.id_generator import IdGenerator
from procuregraph.domain.shared.ids import AgentId


@dataclass(frozen=True)
class CreateAgentCommand:
    name: str
    description: str
    rules: tuple[str, ...] = ()


@dataclass(frozen=True)
class CreateAgentResult:
    agent_id: AgentId
    replayed: bool = False


@dataclass(frozen=True)
class CreateAgent:
    """Agents start draft with no grants; spend authority is a separate human act."""

    uow: UnitOfWorkFactory
    ids: IdGenerator
    publisher: EventPublisher

    async def execute(self, command: CreateAgentCommand) -> CreateAgentResult:
        async with self.uow() as uow:
            existing = await uow.agents.by_name(command.name)
            if existing is not None:
                return CreateAgentResult(agent_id=existing.id, replayed=True)
            agent = AgentDefinition(
                id=AgentId(self.ids.new_id()),
                name=command.name,
                description=command.description,
                rules=command.rules,
            )
            await uow.agents.add(agent)
            await uow.commit()
        await self.publisher.publish((AgentCreated(agent.id, agent.name),))
        return CreateAgentResult(agent_id=agent.id)
