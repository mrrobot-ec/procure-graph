"""Persistence records owned by procurement tasks."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from procuregraph.domain.shared.ids import MissionId, ProviderId, TaskId


class TaskKind(StrEnum):
    AUDITION = "audition"
    PURCHASE = "purchase"
    VERIFICATION = "verification"


class TaskStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


@dataclass(frozen=True)
class ProcurementTask:
    id: TaskId
    mission_id: MissionId
    kind: TaskKind
    provider_id: ProviderId | None
    status: TaskStatus = TaskStatus.PENDING
