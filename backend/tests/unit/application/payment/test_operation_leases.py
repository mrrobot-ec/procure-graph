"""Rail-operation lease ownership and expiry decisions."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from procuregraph.application.payment.operation_leases import (
    acquire_operation,
    lease_deadline,
    lease_is_foreign_and_live,
)
from procuregraph.application.ports.rail_operations import RailOperationType
from procuregraph.application.ports.records import RailOperation, RailOperationStatus
from procuregraph.domain.payment.rail import Rail
from tests.unit.application.payment.conftest import PROPOSAL

NOW = datetime(2026, 8, 5, tzinfo=UTC)
OWNER = UUID(int=1)
OTHER = UUID(int=2)


class Repo:
    def __init__(self, claimed: bool = True) -> None:
        self.claimed = claimed

    async def try_take_over(self, operation_id, owner, lease_expires_at):
        del operation_id, owner, lease_expires_at
        return self.claimed


def operation(status: RailOperationStatus = RailOperationStatus.IN_PROGRESS) -> RailOperation:
    return RailOperation(
        id=UUID(int=3),
        rail=Rail.RAIN_CARD,
        operation_type=RailOperationType.FREEZE_CARD,
        proposal_id=PROPOSAL,
        idempotency_key="freeze:test",
        request_digest="digest",
        status=status,
    )


def test_deadline_and_foreign_live_lease() -> None:
    item = operation()
    item.owner = OTHER
    item.lease_expires_at = NOW + timedelta(seconds=1)

    assert lease_deadline(NOW) > NOW
    assert lease_is_foreign_and_live(item, OWNER, NOW)


async def test_owned_live_lease_is_kept_without_repository_call() -> None:
    item = operation()
    item.owner = OWNER
    item.lease_expires_at = NOW + timedelta(seconds=1)

    assert await acquire_operation(Repo(), item, OWNER, NOW) is True  # type: ignore[arg-type]


async def test_expired_lease_is_taken_over_and_terminal_is_not() -> None:
    item = operation()
    item.owner = OTHER
    item.lease_expires_at = NOW - timedelta(seconds=1)

    assert await acquire_operation(Repo(), item, OWNER, NOW) is True  # type: ignore[arg-type]
    assert item.owner == OWNER
    assert (
        await acquire_operation(
            Repo(),
            operation(RailOperationStatus.SUCCEEDED),
            OWNER,
            NOW,  # type: ignore[arg-type]
        )
        is False
    )


async def test_live_foreign_or_failed_takeover_is_not_acquired() -> None:
    item = operation()
    item.owner = OTHER
    item.lease_expires_at = NOW + timedelta(seconds=1)

    assert await acquire_operation(Repo(), item, OWNER, NOW) is False  # type: ignore[arg-type]
    item.lease_expires_at = NOW - timedelta(seconds=1)
    assert await acquire_operation(Repo(False), item, OWNER, NOW) is False  # type: ignore[arg-type]
