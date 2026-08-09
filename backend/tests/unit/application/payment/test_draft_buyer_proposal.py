"""draft_buyer_proposal: live buyer acceptance over immutable selected facts."""

from dataclasses import dataclass
from uuid import UUID

import pytest

from procuregraph.application.payment.draft_buyer_proposal import (
    BuyerProposalContextError,
    DraftBuyerProposal,
    DraftBuyerProposalCommand,
)
from procuregraph.application.ports.buyer_proposal import (
    BuyerProposalContext,
    BuyerProposalDecision,
)
from procuregraph.domain.shared.ids import PaymentId
from tests.unit.application.conftest import (
    LEGACYBATCH_OFFER,
    MISSION,
    PURCHASE_TASK,
    SeededMission,
)
from tests.unit.application.fakes import Stores, uow_factory

PROPOSAL = PaymentId(UUID("00000000-0000-0000-0000-00000000b001"))


@dataclass
class RecordingBuyer:
    decision: BuyerProposalDecision
    context: BuyerProposalContext | None = None

    async def propose(self, context: BuyerProposalContext) -> BuyerProposalDecision:
        self.context = context
        return self.decision


def command() -> DraftBuyerProposalCommand:
    return DraftBuyerProposalCommand(MISSION, PROPOSAL, LEGACYBATCH_OFFER)


async def test_fixture_mode_builds_the_same_trusted_draft_without_an_llm(
    stores: Stores, mission: SeededMission
) -> None:
    result = await DraftBuyerProposal(uow_factory(stores), None).execute(command())
    assert result.draft is not None
    assert result.draft.offer_id == LEGACYBATCH_OFFER
    assert result.draft.amount_minor == 1200
    assert result.draft.merchant_id == "legacybatch"
    assert result.draft.task_link.task_id == PURCHASE_TASK
    assert result.draft.offer_id in mission.stores.offers


async def test_live_mode_sends_trusted_coordinates_and_uses_only_the_trusted_draft(
    stores: Stores, mission: SeededMission
) -> None:
    buyer = RecordingBuyer(BuyerProposalDecision(True))
    result = await DraftBuyerProposal(uow_factory(stores), buyer).execute(command())
    assert result.draft is not None
    assert buyer.context is not None
    assert buyer.context.coordinates.amount.amount_minor == 1200
    assert buyer.context.coordinates.task_id == PURCHASE_TASK
    assert buyer.context.coordinates.pool_id == mission.purchase_pool.id
    assert buyer.context.provider_record["merchant_id"] == "legacybatch"


async def test_a_buyer_decline_returns_no_spend_draft(
    stores: Stores, mission: SeededMission
) -> None:
    del mission
    buyer = RecordingBuyer(BuyerProposalDecision(False, ("authority_claim",)))
    result = await DraftBuyerProposal(uow_factory(stores), buyer).execute(command())
    assert result.draft is None
    assert result.flags == ("authority_claim",)


async def test_a_persisted_proposal_replays_without_a_second_model_call(
    stores: Stores, mission: SeededMission
) -> None:
    mission.add_proposal(PROPOSAL)
    buyer = RecordingBuyer(BuyerProposalDecision(False))
    result = await DraftBuyerProposal(uow_factory(stores), buyer).execute(command())
    assert result.draft is not None
    assert buyer.context is None


@pytest.mark.usefixtures("mission")
async def test_a_nonselected_offer_is_rejected(stores: Stores) -> None:
    stores.selected_offer.clear()
    with pytest.raises(BuyerProposalContextError):
        await DraftBuyerProposal(uow_factory(stores), None).execute(command())


@pytest.mark.usefixtures("mission")
async def test_a_missing_purchase_pool_is_rejected(stores: Stores) -> None:
    stores.pools.clear()
    with pytest.raises(BuyerProposalContextError, match="purchase pool"):
        await DraftBuyerProposal(uow_factory(stores), None).execute(command())
