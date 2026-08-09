"""One leased worker for rail-operation replay and webhook reconciliation jobs."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Self
from uuid import UUID, uuid4

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from procuregraph.application.payment.compensate import Compensate
from procuregraph.application.payment.confirm_settlement import ConfirmSettlement
from procuregraph.application.payment.execute_payment import ExecutePayment
from procuregraph.application.payment.operation_leases import lease_deadline
from procuregraph.application.payment.reconcile_rail_status import (
    ReconcileRailStatus,
    ReconcileRailStatusCommand,
)
from procuregraph.application.ports.rail_operations import (
    RailOperation,
    RailOperationStatus,
    RailOperationType,
)
from procuregraph.infrastructure.db.reconciliation_jobs import (
    SqlReconciliationJobs,
    enqueue_reconciliation_job,
)
from procuregraph.infrastructure.db.unit_of_work import SqlAlchemyUnitOfWork
from procuregraph.infrastructure.db.webhook_inbox import PostgresWebhookInbox
from procuregraph.infrastructure.graph.container import GraphContainer

_logger = structlog.get_logger()


@dataclass(frozen=True, slots=True)
class PaymentRecoveryServices:
    execute: ExecutePayment
    confirm: ConfirmSettlement
    compensate: Compensate
    reconcile: ReconcileRailStatus


class PaymentRecoveryWorker:
    """Sweep every unfinished payment side effect without holding DB locks over IO."""

    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        inbox: PostgresWebhookInbox,
        services: PaymentRecoveryServices,
        poll_interval_seconds: float = 1.0,
        batch_size: int = 100,
    ) -> None:
        if poll_interval_seconds <= 0 or batch_size <= 0:
            raise ValueError("payment recovery poll settings must be positive")
        self._sessions = sessions
        self._inbox = inbox
        self._services = services
        self._jobs = SqlReconciliationJobs(sessions)
        self._poll_interval_seconds = poll_interval_seconds
        self._batch_size = batch_size

    @classmethod
    def from_graph(
        cls,
        sessions: async_sessionmaker[AsyncSession],
        inbox: PostgresWebhookInbox,
        graph: GraphContainer,
    ) -> Self:
        return cls(
            sessions,
            inbox,
            PaymentRecoveryServices(
                graph.execute_payment,
                graph.confirm_settlement,
                graph.compensate,
                graph.reconcile_rail_status,
            ),
        )

    async def sweep_once(self) -> int:
        """Retry inbox rows, replay leased operations, then execute woken jobs."""
        recovered = await self._inbox.sweep_once()
        owner = uuid4()
        recovered += await self._sweep_operations(owner)
        recovered += await self._sweep_jobs(owner)
        return recovered

    async def run(self, stop: asyncio.Event) -> None:
        while not stop.is_set():
            try:
                await self.sweep_once()
            except Exception as error:  # the next poll is the recovery boundary
                _logger.error("payment_recovery.sweep_failed", error_type=type(error).__name__)
            try:
                await asyncio.wait_for(stop.wait(), timeout=self._poll_interval_seconds)
            except TimeoutError:
                continue

    async def _sweep_operations(self, owner: UUID) -> int:
        async with SqlAlchemyUnitOfWork(self._sessions) as uow:
            operations = await uow.rail_operations.claim_unfinished(
                owner, lease_deadline(datetime.now(UTC)), self._batch_size
            )
            await uow.commit()
        recovered = 0
        for operation in operations:
            try:
                recovered += int(await self._recover_operation(operation, owner))
            except Exception as error:
                _logger.warning(
                    "payment_recovery.operation_failed",
                    operation_id=str(operation.id),
                    operation_type=operation.operation_type.value,
                    error_type=type(error).__name__,
                )
        return recovered

    async def _recover_operation(  # noqa: PLR0911
        self, operation: RailOperation, owner: UUID
    ) -> bool:
        if operation.operation_type is RailOperationType.SUBMIT_PAYMENT:
            if operation.status is RailOperationStatus.UNKNOWN:
                return await self._enqueue_unknown_submit(operation)
            return await self._services.execute.recover(operation, owner)
        if operation.operation_type is RailOperationType.FREEZE_CARD:
            return await self._services.reconcile.recover(operation, owner)
        if operation.operation_type is RailOperationType.RETIRE_CARD:
            payload = operation.recovery_payload or {}
            if payload.get("outcome") == "confirmed":
                return await self._services.confirm.recover(operation, owner)
            if payload.get("outcome") == "compensated":
                return await self._services.compensate.recover(operation, owner)
        if operation.operation_type in {
            RailOperationType.REVERSE_PAYMENT,
            RailOperationType.REFUND_PAYMENT,
        }:
            return await self._services.compensate.recover_rollback(operation, owner)
        return False

    async def _enqueue_unknown_submit(self, operation: RailOperation) -> bool:
        if operation.attempt_id is None:
            return False
        async with SqlAlchemyUnitOfWork(self._sessions) as uow:
            attempt = await uow.attempts.get(operation.attempt_id)
        async with self._sessions() as session, session.begin():
            await enqueue_reconciliation_job(session, attempt.id, attempt.mission_id)
        return True

    async def _sweep_jobs(self, owner: UUID) -> int:
        jobs = await self._jobs.claim(owner, lease_deadline(datetime.now(UTC)), self._batch_size)
        completed = 0
        for job in jobs:
            agent_id = await self._jobs.agent_for(job.mission_id)
            if agent_id is None:
                await self._jobs.retry(job.attempt_id, owner, "mission_agent_not_found")
                continue
            try:
                await self._services.reconcile.execute(
                    ReconcileRailStatusCommand(job.mission_id, job.attempt_id, agent_id)
                )
            except Exception as error:
                await self._jobs.retry(job.attempt_id, owner, f"{type(error).__name__}:{error}")
                continue
            completed += int(await self._jobs.complete(job.attempt_id, owner))
        return completed


__all__ = ["PaymentRecoveryServices", "PaymentRecoveryWorker"]
