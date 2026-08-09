from typing import Protocol

from procuregraph.domain.agents.definition import AgentDefinition
from procuregraph.domain.shared.ids import AgentId


class AgentsRepository(Protocol):
    async def add(self, agent: AgentDefinition) -> None: ...

    async def get(self, agent_id: AgentId) -> AgentDefinition: ...

    async def get_for_update(self, agent_id: AgentId) -> AgentDefinition: ...

    async def by_name(self, name: str) -> AgentDefinition | None: ...
