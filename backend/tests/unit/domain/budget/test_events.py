"""Budget events are frozen records with stable event types."""

from uuid import UUID

from procuregraph.domain.budget.events import (
    FundsAllocated,
    FundsCommitted,
    FundsReleased,
    FundsReserved,
    FundsTransferred,
)
from procuregraph.domain.shared.ids import PaymentId, PoolId
from procuregraph.domain.shared.money import Money
from tests.unit.domain.budget.conftest import MISSION

POOL = PoolId(UUID(int=0x10))
TARGET = PoolId(UUID(int=0x11))
PROPOSAL = PaymentId(UUID(int=0x77))
AMOUNT = Money(100, "USD")


def test_event_types_are_stable_ledger_vocabulary() -> None:
    assert FundsAllocated.event_type == "funds_allocated"
    assert FundsReserved.event_type == "funds_reserved"
    assert FundsCommitted.event_type == "funds_committed"
    assert FundsReleased.event_type == "funds_released"
    assert FundsTransferred.event_type == "funds_transferred"


def test_events_carry_their_movement_facts() -> None:
    allocated = FundsAllocated(MISSION, POOL, AMOUNT)
    assert allocated.amount == AMOUNT
    reserved = FundsReserved(MISSION, POOL, PROPOSAL, AMOUNT)
    assert reserved.proposal_id == PROPOSAL
    committed = FundsCommitted(MISSION, POOL, PROPOSAL, AMOUNT)
    assert committed.pool_id == POOL
    released = FundsReleased(MISSION, POOL, PROPOSAL, AMOUNT)
    assert released.mission_id == MISSION
    transferred = FundsTransferred(MISSION, POOL, TARGET, AMOUNT)
    assert transferred.target_pool_id == TARGET
