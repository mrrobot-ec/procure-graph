"""Payment domain events."""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from procuregraph.domain.shared.events import DomainEvent
from procuregraph.domain.shared.ids import AttemptId, MissionId, PaymentId
from procuregraph.domain.shared.money import Money


@dataclass(frozen=True)
class PaymentProposed(DomainEvent):
    event_type: ClassVar[str] = "payment_proposed"
    mission_id: MissionId
    proposal_id: PaymentId
    amount: Money


@dataclass(frozen=True)
class PaymentSettled(DomainEvent):
    event_type: ClassVar[str] = "payment_settled"
    mission_id: MissionId
    proposal_id: PaymentId
    attempt_id: AttemptId


@dataclass(frozen=True)
class PaymentFailed(DomainEvent):
    event_type: ClassVar[str] = "payment_failed"
    mission_id: MissionId
    proposal_id: PaymentId
    attempt_id: AttemptId


@dataclass(frozen=True)
class SettlementUnknown(DomainEvent):
    event_type: ClassVar[str] = "settlement_unknown"
    mission_id: MissionId
    proposal_id: PaymentId
    attempt_id: AttemptId


@dataclass(frozen=True)
class PaymentCompensated(DomainEvent):
    event_type: ClassVar[str] = "payment_compensated"
    mission_id: MissionId
    proposal_id: PaymentId
