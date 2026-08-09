"""SQL read-model adapter for immutable prompt versions and eval reports."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import cast
from uuid import UUID

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from procuregraph.application.ports.prompt_queries import (
    EvalReportReadModel,
    PromptVersionReadModel,
)
from procuregraph.domain.shared.ids import AgentId, PromptVersionId
from procuregraph.infrastructure.db.row_types import PersistenceRow
from procuregraph.infrastructure.db.tables import prompt_versions


class SqlPromptQueries:
    """Reads prompt registry projections without loading prompt aggregates."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def list_versions(self, agent_id: AgentId) -> tuple[PromptVersionReadModel, ...]:
        async with self._sessions() as session:
            rows = (await session.execute(_versions_statement(agent_id))).mappings().all()
        return tuple(_version_model(row) for row in rows)

    async def eval_report(self, prompt_version_id: PromptVersionId) -> EvalReportReadModel | None:
        async with self._sessions() as session:
            row = (
                (await session.execute(_report_statement(prompt_version_id)))
                .mappings()
                .one_or_none()
            )
        if row is None or row["eval_report"] is None:
            return None
        return _report_model(row)


def _versions_statement(agent_id: AgentId) -> Select[tuple[object, ...]]:
    return cast(
        "Select[tuple[object, ...]]",
        select(
            prompt_versions.c.id,
            prompt_versions.c.agent_id,
            prompt_versions.c.version,
            prompt_versions.c.content_hash,
            prompt_versions.c.boilerplate_hash,
            prompt_versions.c.gated_at,
        )
        .where(prompt_versions.c.agent_id == agent_id)
        .order_by(prompt_versions.c.version),
    )


def _report_statement(prompt_version_id: PromptVersionId) -> Select[tuple[object, ...]]:
    return cast(
        "Select[tuple[object, ...]]",
        select(prompt_versions.c.id, prompt_versions.c.eval_report).where(
            prompt_versions.c.id == prompt_version_id
        ),
    )


def _version_model(row: PersistenceRow) -> PromptVersionReadModel:
    return PromptVersionReadModel(
        id=PromptVersionId(cast(UUID, row["id"])),
        agent_id=AgentId(cast(UUID, row["agent_id"])),
        version=cast(int, row["version"]),
        content_hash=cast(str, row["content_hash"]),
        boilerplate_hash=cast(str, row["boilerplate_hash"]),
        gated_at=cast(datetime | None, row["gated_at"]),
    )


def _report_model(row: PersistenceRow) -> EvalReportReadModel:
    report = cast(Mapping[str, object], row["eval_report"])
    metrics = cast(Mapping[str, object], report["metrics"])
    raw = cast(Mapping[str, object], report["raw"])
    return EvalReportReadModel(
        prompt_version_id=PromptVersionId(cast(UUID, row["id"])),
        metrics={key: float(cast(float | int, value)) for key, value in metrics.items()},
        determinism_runs=int(cast(int, report["determinism_runs"])),
        determinism_passes=int(cast(int, report["determinism_passes"])),
        raw={key: str(value) for key, value in raw.items()},
    )


__all__ = ["SqlPromptQueries"]
