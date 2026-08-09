"""Immutable independent-verification evidence records."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from procuregraph.domain.shared.ids import AttemptId, MissionId, TaskId


@dataclass(frozen=True, slots=True)
class OutcomeVerificationRecord:
    id: UUID
    mission_id: MissionId
    task_id: TaskId
    attempt_id: AttemptId
    quality_bp: int
    elapsed_ms: int
    verdict: str


class OutcomeVerificationsRepository(Protocol):
    async def add(self, verification: OutcomeVerificationRecord) -> None: ...

    async def get(self, verification_id: UUID) -> OutcomeVerificationRecord | None: ...

    async def for_attempt(self, attempt_id: AttemptId) -> OutcomeVerificationRecord | None: ...
