"""Shared lease decisions for crash-replayable rail operations."""

from __future__ import annotations

from datetime import datetime, timedelta
from uuid import UUID

from procuregraph.application.ports.rail_operations import (
    RailOperation,
    RailOperationStatus,
)
from procuregraph.application.ports.rail_operations_repository import RailOperationsRepository

LEASE_DURATION = timedelta(seconds=30)
UNFINISHED_OPERATION_STATUSES = frozenset(
    {
        RailOperationStatus.IN_PROGRESS,
        RailOperationStatus.PREPARED,
        RailOperationStatus.UNKNOWN,
    }
)


def lease_deadline(now: datetime) -> datetime:
    return now + LEASE_DURATION


def lease_is_foreign_and_live(operation: RailOperation, owner: UUID, now: datetime) -> bool:
    return (
        operation.owner is not None
        and operation.owner != owner
        and operation.lease_expires_at is not None
        and operation.lease_expires_at > now
    )


async def acquire_operation(
    repository: RailOperationsRepository,
    operation: RailOperation,
    owner: UUID,
    now: datetime,
) -> bool:
    """Keep an owned lease or atomically take an expired/unowned unfinished claim."""
    if operation.status not in UNFINISHED_OPERATION_STATUSES:
        return False
    if operation.owner == owner and operation.lease_expires_at is not None:
        return operation.lease_expires_at > now
    if lease_is_foreign_and_live(operation, owner, now):
        return False
    deadline = lease_deadline(now)
    claimed = await repository.try_take_over(operation.id, owner, deadline)
    if claimed:
        operation.owner = owner
        operation.lease_expires_at = deadline
    return claimed


__all__ = [
    "LEASE_DURATION",
    "UNFINISHED_OPERATION_STATUSES",
    "acquire_operation",
    "lease_deadline",
    "lease_is_foreign_and_live",
]
