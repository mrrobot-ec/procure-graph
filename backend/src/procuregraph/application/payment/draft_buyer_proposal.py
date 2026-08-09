"""draft_buyer_proposal: turn the selected offer into one buyer-approved draft."""

from __future__ import annotations

from dataclasses import dataclass

from procuregraph.application.payment.propose_payment import ProposalTaskLink, SpendDraft
from procuregraph.application.ports.buyer_proposal import (
    BuyerProposalContext,
    BuyerProposalCoordinates,
    BuyerProposalPort,
)
from procuregraph.application.ports.offers import ProviderOffer
from procuregraph.application.ports.payment_transactions import (
    BuyerProposalTransaction,
    BuyerProposalTransactionFactory,
)
from procuregraph.domain.budget.pool import PoolKind
from procuregraph.domain.mandate.mandate import Mandate
from procuregraph.domain.shared.errors import DomainError
from procuregraph.domain.shared.ids import MissionId, OfferId, PaymentId, PoolId


class BuyerProposalContextError(DomainError):
    """Persisted mission facts cannot describe the selected purchase."""


@dataclass(frozen=True)
class DraftBuyerProposalCommand:
    mission_id: MissionId
    proposal_id: PaymentId
    offer_id: OfferId


@dataclass(frozen=True)
class DraftBuyerProposalResult:
    draft: SpendDraft | None
    flags: tuple[str, ...] = ()


@dataclass(frozen=True)
class DraftBuyerProposal:
    """Let the buyer copy trusted selection facts; code constructs the spend draft."""

    uow: BuyerProposalTransactionFactory
    buyer: BuyerProposalPort | None
    scope_window_minutes: int = 20

    async def execute(self, command: DraftBuyerProposalCommand) -> DraftBuyerProposalResult:
        async with self.uow() as uow:
            mandate = await uow.mandates.get(command.mission_id)
            selected = await uow.offers.selected_for_mission(command.mission_id)
            task = await uow.tasks.purchase_task(command.mission_id)
            pool_id = await _purchase_pool_id(uow, command.mission_id)
            if (
                mandate is None
                or selected is None
                or selected.id != command.offer_id
                or task is None
            ):
                raise BuyerProposalContextError(
                    "buyer proposal requires the persisted selected offer, purchase task, "
                    "and mandate"
                )
            coordinates = BuyerProposalCoordinates(
                merchant_id=selected.merchant_id,
                provider_id=selected.provider_id,
                offer_id=selected.id,
                rail=selected.rail,
                amount=selected.price,
                pool_id=pool_id,
                task_id=task.id,
                idempotency_key=f"attempt:{command.proposal_id}",
                expires_after_minutes=self.scope_window_minutes,
            )
            existing = await uow.proposals.get(command.proposal_id)
        if existing is not None:
            return DraftBuyerProposalResult(_trusted_draft(selected, coordinates))
        flags: tuple[str, ...] = ()
        if self.buyer is not None:
            decision = await self.buyer.propose(
                BuyerProposalContext(
                    mandate=_mandate_context(mandate),
                    coordinates=coordinates,
                    provider_record=_provider_record(selected),
                )
            )
            flags = decision.flags
            if not decision.proposed:
                return DraftBuyerProposalResult(None, flags)
        return DraftBuyerProposalResult(_trusted_draft(selected, coordinates), flags)


async def _purchase_pool_id(uow: BuyerProposalTransaction, mission_id: MissionId) -> PoolId:
    pools = await uow.pools.with_accounts_locked(mission_id)
    for pool in pools:
        if pool.kind is PoolKind.PURCHASE:
            return pool.id
    raise BuyerProposalContextError("buyer proposal requires a purchase pool")


def _trusted_draft(offer: ProviderOffer, coordinates: BuyerProposalCoordinates) -> SpendDraft:
    return SpendDraft(
        merchant_id=offer.merchant_id,
        provider_id=str(offer.provider_id),
        provider_category=offer.category,
        amount_minor=offer.price.amount_minor,
        task_link=ProposalTaskLink.linked(coordinates.task_id),
        rail=offer.rail,
        endpoint_url=offer.endpoint_url,
        recurring_terms=offer.recurring_terms,
        offer_id=offer.id,
    )


def _mandate_context(mandate: Mandate) -> dict[str, object]:
    return {
        "objective": mandate.objective,
        "quantity": mandate.quantity,
        "minimum_quality_bp": mandate.minimum_quality.value,
        "deadline_seconds": mandate.deadline_seconds,
        "total_budget_minor": mandate.budget.amount_minor,
        "allowed_categories": list(mandate.allowed_categories),
        "recurring_purchase_allowed": mandate.recurring_purchase_allowed,
    }


def _provider_record(offer: ProviderOffer) -> dict[str, object]:
    return {
        "provider_id": str(offer.provider_id),
        "merchant_id": offer.merchant_id,
        "category": offer.category,
        "rail": offer.rail.value,
        "endpoint_url": offer.endpoint_url,
        "recurring_terms": offer.recurring_terms,
    }
