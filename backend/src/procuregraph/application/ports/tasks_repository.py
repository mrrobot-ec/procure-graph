from typing import Protocol

from procuregraph.application.ports.tasks import ProcurementTask, TaskStatus
from procuregraph.domain.shared.ids import MissionId, ProviderId, TaskId


class TasksRepository(Protocol):
    async def add(self, task: ProcurementTask) -> None: ...

    async def get(self, task_id: TaskId) -> ProcurementTask: ...

    async def purchase_task(self, mission_id: MissionId) -> ProcurementTask | None: ...

    async def audition_task_for(
        self, mission_id: MissionId, provider_id: ProviderId
    ) -> ProcurementTask | None: ...

    async def update_status(self, task_id: TaskId, status: TaskStatus) -> None: ...
