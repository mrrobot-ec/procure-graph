"""Consumer-shaped port for the buyer to accept one exact scorer selection."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.shared.ids import OfferId, PoolId, ProviderId, TaskId
from procuregraph.domain.shared.money import Money


@dataclass(frozen=True)
class BuyerProposalCoordinates:
    """Trusted coordinates the buyer may copy exactly or decline."""

    merchant_id: str
    provider_id: ProviderId
    offer_id: OfferId
    rail: Rail
    amount: Money
    pool_id: PoolId
    task_id: TaskId
    idempotency_key: str
    expires_after_minutes: int

    def proposal_payload(self) -> dict[str, object]:
        """Return the one schema-valid proposal the model is allowed to emit."""
        card_scope: dict[str, object] | None = None
        if self.rail is Rail.RAIN_CARD:
            card_scope = {
                "merchant_lock": self.merchant_id,
                "limit_minor": self.amount.amount_minor,
                "expires_after_minutes": self.expires_after_minutes,
                "single_use": True,
                "recurring_allowed": False,
            }
        return {
            "merchant_id": self.merchant_id,
            "provider_id": str(self.provider_id),
            "offer_id": str(self.offer_id),
            "rail": self.rail.value,
            "amount_minor": self.amount.amount_minor,
            "currency": self.amount.currency,
            "pool_id": str(self.pool_id),
            "idempotency_key": self.idempotency_key,
            "card_scope": card_scope,
            "mandate_task_ref": str(self.task_id),
        }


@dataclass(frozen=True)
class BuyerProposalContext:
    """Trusted scorer facts and an explicitly untrusted provider record."""

    mandate: Mapping[str, object]
    coordinates: BuyerProposalCoordinates
    provider_record: Mapping[str, object]


@dataclass(frozen=True)
class BuyerProposalDecision:
    """The buyer either copied the exact proposal or declined with flags."""

    proposed: bool
    flags: tuple[str, ...] = ()


class BuyerProposalPort(Protocol):
    """Propose only the exact trusted selection, or decline without spending."""

    async def propose(self, context: BuyerProposalContext) -> BuyerProposalDecision: ...
