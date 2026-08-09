"""Durable persistence boundary for issuer-backed card-scope proof operations."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from procuregraph.application.ports.card_authorization import CardAuthorizationResult
from procuregraph.application.ports.rail_operations import RailOperation
from procuregraph.domain.shared.ids import MissionId, PaymentId
from procuregraph.domain.shared.money import Money

ACTIVE_SCOPE_PROBE = "active_scope"
RETIRED_CARD_PROBE = "retired_card"


@dataclass(frozen=True, slots=True)
class CardProbeContext:
    mission_id: MissionId
    payment_id: PaymentId


@dataclass(frozen=True, slots=True)
class CardProbeTarget:
    context: CardProbeContext
    phase: str
    card_ref: str
    merchant_id: str
    amount: Money


class CardProbeInProgressError(RuntimeError):
    """Another worker owns the durable probe claim."""


class CardProbeRepository(Protocol):
    async def request(self, mission_id: MissionId) -> None: ...

    async def pending_active(
        self, card_ref: str, merchant_id: str, amount: Money
    ) -> CardProbeTarget | None: ...

    async def pending_retired(self, mission_id: MissionId) -> CardProbeTarget | None: ...

    async def claim(self, target: CardProbeTarget) -> RailOperation | None: ...

    async def complete(
        self,
        target: CardProbeTarget,
        result: CardAuthorizationResult,
        operation: RailOperation,
    ) -> None: ...

    async def record_checkout(
        self,
        card_ref: str,
        merchant_id: str,
        amount: Money,
        result: CardAuthorizationResult,
    ) -> None: ...


__all__ = [
    "ACTIVE_SCOPE_PROBE",
    "RETIRED_CARD_PROBE",
    "CardProbeContext",
    "CardProbeInProgressError",
    "CardProbeRepository",
    "CardProbeTarget",
]
