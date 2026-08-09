"""SqlAgentEditor: registry edits and draft deletion behind the API's port.

Only mutable identity fields move here. Deletion is deliberately restricted to
DRAFT agents: an agent that ever held spend authority is evidence, and the
`spend_grants`/`prompt_versions` rows that reference it must not be orphaned.
A non-draft delete reports `False` — the router turns that into a 404 rather
than a silent success, which is the honest answer for "no deletable agent here".
"""

from __future__ import annotations

from typing import cast
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from procuregraph.application.ports.agent_editor import AgentEdit
from procuregraph.application.ports.agent_queries import AgentReadModel
from procuregraph.domain.agents.status import AgentStatus
from procuregraph.domain.shared.ids import AgentId, PromptVersionId
from procuregraph.infrastructure.db.row_types import PersistenceRow
from procuregraph.infrastructure.db.tables import agent_definitions

_COLUMNS = (
    agent_definitions.c.id,
    agent_definitions.c.name,
    agent_definitions.c.description,
    agent_definitions.c.rules,
    agent_definitions.c.status,
    agent_definitions.c.active_prompt_version_id,
)


class SqlAgentEditor:
    """Applies partial identity edits and draft deletion in one transaction each."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def update(self, agent_id: AgentId, edit: AgentEdit) -> AgentReadModel | None:
        """Apply the non-None fields of a partial edit; None means no such agent."""
        values = _values(edit)
        async with self._sessions() as session, session.begin():
            if values:
                await session.execute(
                    update(agent_definitions)
                    .where(agent_definitions.c.id == agent_id)
                    .values(**values)
                )
            row = (
                (await session.execute(select(*_COLUMNS).where(agent_definitions.c.id == agent_id)))
                .mappings()
                .one_or_none()
            )
        return None if row is None else _model(row)

    async def delete(self, agent_id: AgentId) -> bool:
        """Delete a DRAFT definition; report whether a deletable row existed."""
        async with self._sessions() as session, session.begin():
            deleted = (
                (
                    await session.execute(
                        delete(agent_definitions)
                        .where(
                            agent_definitions.c.id == agent_id,
                            agent_definitions.c.status == str(AgentStatus.DRAFT),
                        )
                        .returning(agent_definitions.c.id)
                    )
                )
                .scalars()
                .all()
            )
        return len(deleted) > 0


def _values(edit: AgentEdit) -> dict[str, object]:
    values: dict[str, object] = {}
    if edit.name is not None:
        values["name"] = edit.name
    if edit.description is not None:
        values["description"] = edit.description
    if edit.rules is not None:
        values["rules"] = list(edit.rules)
    return values


def _model(row: PersistenceRow) -> AgentReadModel:
    active = cast(UUID | None, row["active_prompt_version_id"])
    return AgentReadModel(
        id=AgentId(cast(UUID, row["id"])),
        name=cast(str, row["name"]),
        description=cast(str, row["description"]),
        rules=tuple(str(rule) for rule in cast(list[object], row["rules"])),
        status=AgentStatus(cast(str, row["status"])),
        active_prompt_version_id=None if active is None else PromptVersionId(active),
    )


__all__ = ["SqlAgentEditor"]
