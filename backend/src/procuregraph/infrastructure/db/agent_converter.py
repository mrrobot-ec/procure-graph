"""Anti-corruption conversion for agent definitions."""

from __future__ import annotations

from typing import cast
from uuid import UUID

from procuregraph.domain.agents.definition import AgentDefinition
from procuregraph.domain.agents.status import AgentStatus
from procuregraph.domain.shared.ids import AgentId, PromptVersionId
from procuregraph.infrastructure.db.row_types import PersistenceRow


def from_domain(agent: AgentDefinition) -> dict[str, object]:
    return {
        "id": agent.id,
        "name": agent.name,
        "description": agent.description,
        "rules": list(agent.rules),
        "status": agent.status.value,
        "active_prompt_version_id": agent.active_prompt_version_id,
    }


def to_domain(row: PersistenceRow) -> AgentDefinition:
    prompt = cast(UUID | None, row["active_prompt_version_id"])
    return AgentDefinition(
        id=AgentId(cast(UUID, row["id"])),
        name=cast(str, row["name"]),
        description=cast(str, row["description"]),
        rules=tuple(cast(list[str], row["rules"])),
        status=AgentStatus(cast(str, row["status"])),
        active_prompt_version_id=PromptVersionId(prompt) if prompt is not None else None,
    )


__all__ = ["from_domain", "to_domain"]
