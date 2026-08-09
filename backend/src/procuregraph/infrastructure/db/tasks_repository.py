"""Intent-oriented SQL repository for procurement tasks."""

from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from procuregraph.application.ports.records import ProcurementTask, TaskStatus
from procuregraph.domain.shared.ids import MissionId, ProviderId, TaskId
from procuregraph.infrastructure.db import task_converter
from procuregraph.infrastructure.db.tables import procurement_tasks


class SqlTasksRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, task: ProcurementTask) -> None:
        await self._session.execute(
            procurement_tasks.insert().values(**task_converter.from_domain(task))
        )

    async def get(self, task_id: TaskId) -> ProcurementTask:
        row = (
            (
                await self._session.execute(
                    select(procurement_tasks).where(procurement_tasks.c.id == task_id)
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise KeyError(task_id)
        return task_converter.to_domain(row)

    async def purchase_task(self, mission_id: MissionId) -> ProcurementTask | None:
        return await self._find(mission_id, "purchase", None)

    async def audition_task_for(
        self, mission_id: MissionId, provider_id: ProviderId
    ) -> ProcurementTask | None:
        return await self._find(mission_id, "audition", provider_id)

    async def update_status(self, task_id: TaskId, status: TaskStatus) -> None:
        await self._session.execute(
            update(procurement_tasks)
            .where(procurement_tasks.c.id == task_id)
            .values(status=status.value)
        )

    async def _find(
        self, mission_id: MissionId, kind: str, provider_id: ProviderId | None
    ) -> ProcurementTask | None:
        statement = select(procurement_tasks).where(
            procurement_tasks.c.mission_id == mission_id, procurement_tasks.c.kind == kind
        )
        if provider_id is not None:
            statement = statement.where(procurement_tasks.c.provider_id == provider_id)
        row = (await self._session.execute(statement)).mappings().one_or_none()
        return task_converter.to_domain(row) if row is not None else None


__all__ = ["SqlTasksRepository"]
