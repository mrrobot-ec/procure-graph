"""Leased, idempotent reconciliation jobs woken by authenticated rail evidence."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import cast
from uuid import UUID

from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from procuregraph.domain.payment.attempt import AttemptStatus
from procuregraph.domain.shared.ids import AgentId, AttemptId, MissionId
from procuregraph.infrastructure.db.tables import (
    payment_attempts,
    reconciliation_jobs,
    spend_grants,
)


@dataclass(frozen=True, slots=True)
class ReconciliationJob:
    attempt_id: AttemptId
    mission_id: MissionId


async def enqueue_reconciliation_job(
    session: AsyncSession, attempt_id: AttemptId, mission_id: MissionId
) -> None:
    """Wake one per-attempt row; newer evidence fences any stale worker lease."""
    statement = insert(reconciliation_jobs).values(
        attempt_id=attempt_id,
        mission_id=mission_id,
        status="pending",
    )
    await session.execute(
        statement.on_conflict_do_update(
            index_elements=[reconciliation_jobs.c.attempt_id],
            set_={
                "status": "pending",
                "owner": None,
                "lease_expires_at": None,
                "available_at": func.now(),
                "last_error": None,
                "updated_at": func.now(),
            },
        )
    )


class SqlReconciliationJobs:
    """Claim and settle bounded job batches without holding locks during rail IO."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def claim(
        self, owner: UUID, lease_expires_at: datetime, limit: int
    ) -> tuple[ReconciliationJob, ...]:
        async with self._sessions() as session, session.begin():
            candidates = (
                select(reconciliation_jobs.c.attempt_id)
                .join(
                    payment_attempts,
                    payment_attempts.c.id == reconciliation_jobs.c.attempt_id,
                )
                .where(
                    reconciliation_jobs.c.available_at <= func.now(),
                    payment_attempts.c.status.in_(
                        (
                            AttemptStatus.PENDING.value,
                            AttemptStatus.RECONCILING.value,
                            AttemptStatus.SETTLEMENT_UNKNOWN.value,
                        )
                    ),
                    or_(
                        reconciliation_jobs.c.status == "pending",
                        (
                            (reconciliation_jobs.c.status == "in_progress")
                            & (reconciliation_jobs.c.lease_expires_at <= func.now())
                        ),
                    ),
                )
                .order_by(reconciliation_jobs.c.available_at)
                .limit(limit)
                .with_for_update(skip_locked=True)
                .cte("reconciliation_job_candidates")
            )
            rows = (
                (
                    await session.execute(
                        update(reconciliation_jobs)
                        .where(reconciliation_jobs.c.attempt_id == candidates.c.attempt_id)
                        .values(
                            status="in_progress",
                            owner=owner,
                            lease_expires_at=lease_expires_at,
                            attempts=reconciliation_jobs.c.attempts + 1,
                            updated_at=func.now(),
                        )
                        .returning(
                            reconciliation_jobs.c.attempt_id,
                            reconciliation_jobs.c.mission_id,
                        )
                    )
                )
                .mappings()
                .all()
            )
        return tuple(
            ReconciliationJob(
                AttemptId(cast(UUID, row["attempt_id"])),
                MissionId(cast(UUID, row["mission_id"])),
            )
            for row in rows
        )

    async def agent_for(self, mission_id: MissionId) -> AgentId | None:
        async with self._sessions() as session:
            value = await session.scalar(
                select(spend_grants.c.agent_id)
                .where(spend_grants.c.mission_id == mission_id)
                .order_by(spend_grants.c.created_at)
                .limit(1)
            )
        return AgentId(value) if value is not None else None

    async def complete(self, attempt_id: AttemptId, owner: UUID) -> bool:
        async with self._sessions() as session, session.begin():
            result = await session.execute(
                update(reconciliation_jobs)
                .where(
                    reconciliation_jobs.c.attempt_id == attempt_id,
                    reconciliation_jobs.c.status == "in_progress",
                    reconciliation_jobs.c.owner == owner,
                )
                .values(
                    status="completed",
                    owner=None,
                    lease_expires_at=None,
                    last_error=None,
                    updated_at=func.now(),
                )
                .returning(reconciliation_jobs.c.attempt_id)
            )
            return result.scalar_one_or_none() is not None

    async def retry(
        self,
        attempt_id: AttemptId,
        owner: UUID,
        error: str,
        delay: timedelta = timedelta(seconds=5),
    ) -> bool:
        async with self._sessions() as session, session.begin():
            result = await session.execute(
                update(reconciliation_jobs)
                .where(
                    reconciliation_jobs.c.attempt_id == attempt_id,
                    reconciliation_jobs.c.status == "in_progress",
                    reconciliation_jobs.c.owner == owner,
                )
                .values(
                    status="pending",
                    owner=None,
                    lease_expires_at=None,
                    available_at=func.now() + delay,
                    last_error=error[:500],
                    updated_at=func.now(),
                )
                .returning(reconciliation_jobs.c.attempt_id)
            )
            return result.scalar_one_or_none() is not None


__all__ = ["ReconciliationJob", "SqlReconciliationJobs", "enqueue_reconciliation_job"]
