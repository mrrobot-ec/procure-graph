"""AgentEditorPort: API-driven edits and deletion of registry definitions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from procuregraph.application.ports.agent_queries import AgentReadModel
from procuregraph.domain.shared.ids import AgentId


@dataclass(frozen=True, slots=True)
class AgentEdit:
    """A non-empty partial edit validated by the HTTP boundary."""

    name: str | None
    description: str | None
    rules: tuple[str, ...] | None


class AgentEditorPort(Protocol):
    """Applies registry update/delete use cases without exposing repositories."""

    async def update(self, agent_id: AgentId, edit: AgentEdit) -> AgentReadModel | None:
        """Apply mutable identity fields and return the updated projection."""
        ...

    async def delete(self, agent_id: AgentId) -> bool:
        """Delete a draft definition, reporting whether it existed."""
        ...
