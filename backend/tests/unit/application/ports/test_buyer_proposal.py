"""BuyerProposalPort contract vocabulary."""

from uuid import UUID

from procuregraph.application.ports.buyer_proposal import (
    BuyerProposalContext,
    BuyerProposalCoordinates,
    BuyerProposalDecision,
    BuyerProposalPort,
)
from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.shared.ids import OfferId, PoolId, ProviderId, TaskId
from procuregraph.domain.shared.money import USD, Money


def coordinates(rail: Rail = Rail.RAIN_CARD) -> BuyerProposalCoordinates:
    return BuyerProposalCoordinates(
        merchant_id="legacybatch",
        provider_id=ProviderId("legacybatch"),
        offer_id=OfferId(UUID("11111111-1111-4111-8111-111111111111")),
        rail=rail,
        amount=Money(1200, USD),
        pool_id=PoolId(UUID("22222222-2222-4222-8222-222222222222")),
        task_id=TaskId(UUID("33333333-3333-4333-8333-333333333333")),
        idempotency_key="attempt:11111111-1111-4111-8111-111111111111",
        expires_after_minutes=20,
    )


class AcceptingBuyer:
    async def propose(self, context: BuyerProposalContext) -> BuyerProposalDecision:
        assert context.coordinates.merchant_id == "legacybatch"
        return BuyerProposalDecision(True)


async def test_the_port_accepts_the_exact_trusted_selection() -> None:
    port: BuyerProposalPort = AcceptingBuyer()
    decision = await port.propose(
        BuyerProposalContext(
            mandate={"objective": "process_support_ticket_batch"},
            coordinates=coordinates(),
            provider_record={"provider_id": "legacybatch"},
        )
    )
    assert decision == BuyerProposalDecision(True)


def test_rain_coordinates_own_the_exact_card_scope() -> None:
    payload = coordinates().proposal_payload()
    assert payload["amount_minor"] == 1200
    assert payload["card_scope"] == {
        "merchant_lock": "legacybatch",
        "limit_minor": 1200,
        "expires_after_minutes": 20,
        "single_use": True,
        "recurring_allowed": False,
    }


def test_x402_coordinates_never_request_a_card_scope() -> None:
    assert coordinates(Rail.X402).proposal_payload()["card_scope"] is None
