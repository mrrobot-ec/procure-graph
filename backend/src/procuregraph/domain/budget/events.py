"""Budget domain events: journalized money movements, one event per reason."""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from procuregraph.domain.shared.events import DomainEvent
from procuregraph.domain.shared.ids import MissionId, PaymentId, PoolId
from procuregraph.domain.shared.money import Money


@dataclass(frozen=True)
class FundsAllocated(DomainEvent):
    event_type: ClassVar[str] = "funds_allocated"
    mission_id: MissionId
    pool_id: PoolId
    amount: Money


@dataclass(frozen=True)
class FundsReserved(DomainEvent):
    event_type: ClassVar[str] = "funds_reserved"
    mission_id: MissionId
    pool_id: PoolId
    proposal_id: PaymentId
    amount: Money


@dataclass(frozen=True)
class FundsCommitted(DomainEvent):
    event_type: ClassVar[str] = "funds_committed"
    mission_id: MissionId
    pool_id: PoolId
    proposal_id: PaymentId
    amount: Money


@dataclass(frozen=True)
class FundsReleased(DomainEvent):
    event_type: ClassVar[str] = "funds_released"
    mission_id: MissionId
    pool_id: PoolId
    proposal_id: PaymentId
    amount: Money


@dataclass(frozen=True)
class FundsTransferred(DomainEvent):
    event_type: ClassVar[str] = "funds_transferred"
    mission_id: MissionId
    source_pool_id: PoolId
    target_pool_id: PoolId
    amount: Money
