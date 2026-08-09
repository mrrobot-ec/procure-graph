"""Unified payment worker dispatches every leased operation and reconciliation job."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID

import pytest

from procuregraph.application.ports.rail_operations import (
    RailOperation,
    RailOperationStatus,
    RailOperationType,
)
from procuregraph.domain.payment.rail import Rail
from procuregraph.infrastructure.jobs.payment_recovery import (
    PaymentRecoveryServices,
    PaymentRecoveryWorker,
)
from tests.unit.application.payment.conftest import PROPOSAL


class Inbox:
    async def sweep_once(self) -> int:
        return 1


class Handler:
    def __init__(self) -> None:
        self.operations = []

    async def recover(self, operation, owner) -> bool:
        self.operations.append((operation, owner))
        return True

    async def recover_rollback(self, operation, owner) -> bool:
        self.operations.append((operation, owner))
        return True


def operation(kind: RailOperationType, *, outcome: str | None = None) -> RailOperation:
    payload = None if outcome is None else {"outcome": outcome}
    return RailOperation(
        UUID(int=1),
        Rail.RAIN_CARD,
        kind,
        PROPOSAL,
        f"{kind}:key",
        "digest",
        RailOperationStatus.IN_PROGRESS,
        recovery_payload=payload,
    )


def worker() -> tuple[PaymentRecoveryWorker, Handler, Handler, Handler, Handler]:
    execute, confirm, compensate, reconcile = (Handler() for _ in range(4))
    services = PaymentRecoveryServices(execute, confirm, compensate, reconcile)  # type: ignore[arg-type]
    result = PaymentRecoveryWorker(lambda: None, Inbox(), services)  # type: ignore[arg-type]
    return result, execute, confirm, compensate, reconcile


@pytest.mark.parametrize(("poll", "batch"), [(0, 1), (1, 0)])
def test_invalid_poll_settings_fail(poll: float, batch: int) -> None:
    services = PaymentRecoveryServices(*(Handler() for _ in range(4)))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="positive"):
        PaymentRecoveryWorker(lambda: None, Inbox(), services, poll, batch)  # type: ignore[arg-type]


async def test_operation_dispatch_covers_submit_freeze_and_both_retire_outcomes() -> None:
    subject, execute, confirm, compensate, reconcile = worker()
    owner = UUID(int=9)

    assert await subject._recover_operation(operation(RailOperationType.SUBMIT_PAYMENT), owner)
    assert await subject._recover_operation(operation(RailOperationType.FREEZE_CARD), owner)
    assert await subject._recover_operation(
        operation(RailOperationType.RETIRE_CARD, outcome="confirmed"), owner
    )
    assert await subject._recover_operation(
        operation(RailOperationType.RETIRE_CARD, outcome="compensated"), owner
    )
    assert await subject._recover_operation(operation(RailOperationType.REVERSE_PAYMENT), owner)
    assert await subject._recover_operation(operation(RailOperationType.REFUND_PAYMENT), owner)
    assert len(execute.operations) == len(confirm.operations) == 1
    assert len(compensate.operations) == 3
    assert len(reconcile.operations) == 1


async def test_unknown_or_unrecognized_operation_is_not_blindly_acted() -> None:
    subject, *_handlers = worker()
    unknown = operation(RailOperationType.CONFIRM_SETTLEMENT)
    assert not await subject._recover_operation(unknown, UUID(int=9))
    unknown_retire = operation(RailOperationType.RETIRE_CARD, outcome="unexpected")
    assert not await subject._recover_operation(unknown_retire, UUID(int=9))


async def test_unknown_submit_without_an_attempt_is_not_enqueued() -> None:
    subject, *_handlers = worker()
    unknown = operation(RailOperationType.SUBMIT_PAYMENT)
    unknown.status = RailOperationStatus.UNKNOWN
    assert not await subject._recover_operation(unknown, UUID(int=9))


async def test_sweep_once_aggregates_inbox_operations_and_jobs() -> None:
    subject, *_handlers = worker()
    subject._sweep_operations = AsyncMock(return_value=2)  # type: ignore[method-assign]
    subject._sweep_jobs = AsyncMock(return_value=3)  # type: ignore[method-assign]

    assert await subject.sweep_once() == 6


async def test_operation_sweep_continues_after_one_recovery_failure(monkeypatch) -> None:
    subject, *_handlers = worker()
    operations = (
        operation(RailOperationType.SUBMIT_PAYMENT),
        operation(RailOperationType.FREEZE_CARD),
    )

    class RailOperations:
        async def claim_unfinished(self, owner, deadline, limit):
            del owner, deadline, limit
            return operations

    class Uow:
        rail_operations = RailOperations()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def commit(self):
            return None

    monkeypatch.setattr(
        "procuregraph.infrastructure.jobs.payment_recovery.SqlAlchemyUnitOfWork",
        lambda _sessions: Uow(),
    )
    subject._recover_operation = AsyncMock(side_effect=[RuntimeError("boom"), True])  # type: ignore[method-assign]

    assert await subject._sweep_operations(UUID(int=9)) == 1


async def test_job_sweep_retries_missing_agent_and_handler_failure() -> None:
    subject, *_handlers = worker()
    mission = UUID(int=21)
    jobs = [
        SimpleNamespace(attempt_id=UUID(int=31), mission_id=mission),
        SimpleNamespace(attempt_id=UUID(int=32), mission_id=mission),
        SimpleNamespace(attempt_id=UUID(int=33), mission_id=mission),
    ]

    class Jobs:
        def __init__(self):
            self.retried = []

        async def claim(self, *_args):
            return jobs

        async def agent_for(self, mission_id):
            del mission_id
            return None if len(self.retried) == 0 else UUID(int=41)

        async def retry(self, attempt_id, owner, reason):
            self.retried.append((attempt_id, owner, reason))
            return True

        async def complete(self, attempt_id, owner):
            del attempt_id, owner
            return True

    fake_jobs = Jobs()
    subject._jobs = fake_jobs  # type: ignore[assignment]
    subject._services.reconcile.execute = AsyncMock(  # type: ignore[method-assign]
        side_effect=[RuntimeError("rail offline"), SimpleNamespace()]
    )

    assert await subject._sweep_jobs(UUID(int=9)) == 1
    assert fake_jobs.retried[0][2] == "mission_agent_not_found"
    assert fake_jobs.retried[1][2].startswith("RuntimeError:")


async def test_run_stops_on_an_already_set_signal() -> None:
    subject, *_handlers = worker()
    stop = asyncio.Event()
    stop.set()
    await subject.run(stop)


async def test_run_logs_a_failure_and_keeps_polling_after_timeout() -> None:
    subject, *_handlers = worker()
    subject._poll_interval_seconds = 0.001
    stop = asyncio.Event()
    calls = 0

    async def sweep() -> int:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("transient")
        stop.set()
        return 0

    subject.sweep_once = sweep  # type: ignore[method-assign]
    await subject.run(stop)
    assert calls == 2


def test_from_graph_collects_the_four_handlers() -> None:
    handler = Handler()
    graph = SimpleNamespace(
        execute_payment=handler,
        confirm_settlement=handler,
        compensate=handler,
        reconcile_rail_status=handler,
    )
    created = PaymentRecoveryWorker.from_graph(lambda: None, Inbox(), graph)  # type: ignore[arg-type]
    assert created._services.execute is handler
