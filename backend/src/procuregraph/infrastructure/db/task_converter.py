"""Anti-corruption conversion for procurement tasks."""

from __future__ import annotations

from typing import cast
from uuid import UUID

from procuregraph.application.ports.records import ProcurementTask, TaskKind, TaskStatus
from procuregraph.domain.shared.ids import MissionId, ProviderId, TaskId
from procuregraph.infrastructure.db.row_types import PersistenceRow


def from_domain(task: ProcurementTask) -> dict[str, object]:
    return {
        "id": task.id,
        "mission_id": task.mission_id,
        "kind": task.kind.value,
        "provider_id": task.provider_id,
        "status": task.status.value,
    }


def to_domain(row: PersistenceRow) -> ProcurementTask:
    provider = cast(str | None, row["provider_id"])
    return ProcurementTask(
        id=TaskId(cast(UUID, row["id"])),
        mission_id=MissionId(cast(UUID, row["mission_id"])),
        kind=TaskKind(cast(str, row["kind"])),
        provider_id=ProviderId(provider) if provider is not None else None,
        status=TaskStatus(cast(str, row["status"])),
    )


__all__ = ["from_domain", "to_domain"]
