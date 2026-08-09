"""SQL read-model adapter for the agent registry and its evaluation progress.

Evaluation progress is DERIVED from the two rows that already record it — the
agent's status and the newest prompt version's stored eval report — rather than
from a separate progress table that could disagree with them. `total_cases` is
the number of gates the report actually carries; `completed_cases` is how many
of them passed. Nothing here invents a denominator.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import cast
from uuid import UUID

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from procuregraph.application.ports.agent_queries import (
    AgentReadModel,
    EvaluationProgressReadModel,
    EvaluationStatus,
)
from procuregraph.domain.agents.status import AgentStatus
from procuregraph.domain.shared.ids import AgentId, PromptVersionId
from procuregraph.infrastructure.db.row_types import PersistenceRow
from procuregraph.infrastructure.db.tables import agent_definitions, prompt_versions


class SqlAgentQueries:
    """Reads registry projections without loading agent aggregates."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def list_agents(self) -> tuple[AgentReadModel, ...]:
        async with self._sessions() as session:
            rows = (await session.execute(_agents_statement())).mappings().all()
        return tuple(_agent_model(row) for row in rows)

    async def get(self, agent_id: AgentId) -> AgentReadModel | None:
        async with self._sessions() as session:
            row = (await session.execute(_agent_statement(agent_id))).mappings().one_or_none()
        return None if row is None else _agent_model(row)

    async def evaluation_progress(self, agent_id: AgentId) -> EvaluationProgressReadModel | None:
        async with self._sessions() as session:
            agent = (await session.execute(_agent_statement(agent_id))).mappings().one_or_none()
            if agent is None:
                return None
            latest = (await session.execute(_latest_version(agent_id))).mappings().one_or_none()
        return _progress_model(agent, latest)


def _agents_statement() -> Select[tuple[object, ...]]:
    return _agent_columns().order_by(agent_definitions.c.name)


def _agent_statement(agent_id: AgentId) -> Select[tuple[object, ...]]:
    return _agent_columns().where(agent_definitions.c.id == agent_id)


def _agent_columns() -> Select[tuple[object, ...]]:
    return cast(
        "Select[tuple[object, ...]]",
        select(
            agent_definitions.c.id,
            agent_definitions.c.name,
            agent_definitions.c.description,
            agent_definitions.c.rules,
            agent_definitions.c.status,
            agent_definitions.c.active_prompt_version_id,
        ),
    )


def _latest_version(agent_id: AgentId) -> Select[tuple[object, ...]]:
    return cast(
        "Select[tuple[object, ...]]",
        select(prompt_versions.c.id, prompt_versions.c.eval_report, prompt_versions.c.gated_at)
        .where(prompt_versions.c.agent_id == agent_id)
        .order_by(prompt_versions.c.version.desc())
        .limit(1),
    )


def _agent_model(row: PersistenceRow) -> AgentReadModel:
    active = cast(UUID | None, row["active_prompt_version_id"])
    return AgentReadModel(
        id=AgentId(cast(UUID, row["id"])),
        name=cast(str, row["name"]),
        description=cast(str, row["description"]),
        rules=tuple(str(rule) for rule in cast(list[object], row["rules"])),
        status=AgentStatus(cast(str, row["status"])),
        active_prompt_version_id=None if active is None else PromptVersionId(active),
    )


def _progress_model(
    agent: PersistenceRow, latest: PersistenceRow | None
) -> EvaluationProgressReadModel:
    agent_id = AgentId(cast(UUID, agent["id"]))
    if latest is None:
        return EvaluationProgressReadModel(
            agent_id=agent_id,
            status=EvaluationStatus.PENDING,
            completed_cases=0,
            total_cases=0,
        )
    version_id = PromptVersionId(cast(UUID, latest["id"]))
    passed, total = _gate_counts(latest["eval_report"])
    return EvaluationProgressReadModel(
        agent_id=agent_id,
        status=_status(agent, latest),
        completed_cases=passed,
        total_cases=total,
        prompt_version_id=version_id,
    )


def _status(agent: PersistenceRow, latest: PersistenceRow) -> EvaluationStatus:
    if AgentStatus(cast(str, agent["status"])) is AgentStatus.EVALUATING:
        return EvaluationStatus.RUNNING
    if latest["gated_at"] is not None:
        return EvaluationStatus.PASSED
    if latest["eval_report"] is None:
        return EvaluationStatus.PENDING
    return EvaluationStatus.FAILED


def _gate_counts(raw: object) -> tuple[int, int]:
    """Passed/total straight off the report's own metric map — never a guess."""
    if not isinstance(raw, dict):
        return (0, 0)
    metrics = cast(Mapping[str, object], raw).get("metrics")
    if not isinstance(metrics, dict):
        return (0, 0)
    scores = cast(Mapping[str, object], metrics)
    passed = sum(1 for value in scores.values() if isinstance(value, int | float) and value >= 1.0)
    return (passed, len(scores))


__all__ = ["SqlAgentQueries"]
