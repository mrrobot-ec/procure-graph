"""SQL adapter for immutable independent-verification evidence."""

from __future__ import annotations

from typing import cast
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from procuregraph.application.ports.outcome_verifications_repository import (
    OutcomeVerificationRecord,
)
from procuregraph.domain.shared.ids import AttemptId, MissionId, TaskId
from procuregraph.infrastructure.db.row_types import PersistenceRow
from procuregraph.infrastructure.db.tables import outcome_verifications


class SqlOutcomeVerificationsRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, verification: OutcomeVerificationRecord) -> None:
        await self._session.execute(
            outcome_verifications.insert().values(
                id=verification.id,
                mission_id=verification.mission_id,
                task_id=verification.task_id,
                attempt_id=verification.attempt_id,
                quality_bp=verification.quality_bp,
                elapsed_ms=verification.elapsed_ms,
                verdict=verification.verdict,
            )
        )

    async def get(self, verification_id: UUID) -> OutcomeVerificationRecord | None:
        row = (
            (
                await self._session.execute(
                    select(outcome_verifications).where(
                        outcome_verifications.c.id == verification_id
                    )
                )
            )
            .mappings()
            .one_or_none()
        )
        return _to_record(row) if row is not None else None

    async def for_attempt(self, attempt_id: AttemptId) -> OutcomeVerificationRecord | None:
        row = (
            (
                await self._session.execute(
                    select(outcome_verifications).where(
                        outcome_verifications.c.attempt_id == attempt_id
                    )
                )
            )
            .mappings()
            .one_or_none()
        )
        return _to_record(row) if row is not None else None


def _to_record(row: PersistenceRow) -> OutcomeVerificationRecord:
    return OutcomeVerificationRecord(
        id=cast(UUID, row["id"]),
        mission_id=MissionId(cast(UUID, row["mission_id"])),
        task_id=TaskId(cast(UUID, row["task_id"])),
        attempt_id=AttemptId(cast(UUID, row["attempt_id"])),
        quality_bp=cast(int, row["quality_bp"]),
        elapsed_ms=cast(int, row["elapsed_ms"]),
        verdict=cast(str, row["verdict"]),
    )


__all__ = ["SqlOutcomeVerificationsRepository"]
