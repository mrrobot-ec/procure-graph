"""SQL read-model adapter for API-facing mission projections."""

from __future__ import annotations

from collections.abc import Mapping
from typing import cast
from uuid import UUID

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from procuregraph.application.ports.mission_queries import MissionReadModel
from procuregraph.domain.mandate.status import MandateStatus
from procuregraph.domain.shared.ids import MissionId
from procuregraph.infrastructure.db.row_types import PersistenceRow
from procuregraph.infrastructure.db.tables import mandates


class SqlMissionQueries:
    """Reads stable mission projections without loading aggregate repositories."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def get(self, mission_id: MissionId) -> MissionReadModel | None:
        async with self._sessions() as session:
            row = (await session.execute(_mission_statement(mission_id))).mappings().one_or_none()
        return _mission_model(row) if row is not None else None


def _mission_statement(mission_id: MissionId) -> Select[tuple[object, ...]]:
    return cast(
        "Select[tuple[object, ...]]",
        select(
            mandates.c.id,
            mandates.c.status,
            mandates.c.raw_prompt,
            mandates.c.compiled,
            mandates.c.budget_minor,
            mandates.c.quality_target_bp,
            mandates.c.attack_simulation_enabled,
        ).where(mandates.c.id == mission_id),
    )


def _mission_model(row: PersistenceRow) -> MissionReadModel:
    compiled = cast(Mapping[str, object] | None, row["compiled"])
    objective = cast(str, row["raw_prompt"])
    quality = cast(int | None, row["quality_target_bp"])
    if compiled is not None:
        objective = cast(str, compiled.get("objective", objective))
        quality = cast(int, compiled.get("minimum_quality_bp", quality or 0))
    return MissionReadModel(
        id=MissionId(cast(UUID, row["id"])),
        objective=objective,
        status=MandateStatus(cast(str, row["status"])),
        total_budget_minor=cast(int, row["budget_minor"]),
        minimum_quality_bp=quality or 0,
        attack_simulation_enabled=cast(bool, row["attack_simulation_enabled"]),
    )


__all__ = ["SqlMissionQueries"]
