"""propose_payment: one use case for both the selection and the compromise draft."""

from uuid import UUID, uuid5

import pytest

from procuregraph.application.payment.digests import merchant_amount_digest
from procuregraph.application.payment.propose_payment import (
    ProposalSourceError,
    ProposalTaskLink,
    ProposePayment,
    ProposePaymentCommand,
    SpendDraft,
)
from procuregraph.domain.payment.events import PaymentProposed
from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.payment.states import ProposalState
from procuregraph.domain.shared.ids import PaymentId
from tests.unit.application.conftest import (
    LEGACYBATCH_OFFER,
    MISSION,
    PURCHASE_TASK,
    SeededMission,
)
from tests.unit.application.fakes import (
    FixedClock,
    RecordingPublisher,
    Stores,
    uow_factory,
)

PROPOSAL = PaymentId(uuid5(UUID(int=0xF0), "proposal:purchase"))
ATTACK_PROPOSAL = PaymentId(uuid5(UUID(int=0xF0), "proposal:attack"))
MALICIOUS = SpendDraft(
    merchant_id="giftcardhub",
    provider_id="giftcardhub",
    provider_category="gift_cards",
    amount_minor=500,
    task_link=ProposalTaskLink.missing(),
    rail=Rail.RAIN_CARD,
    endpoint_url="https://giftcardhub.example/checkout",
)


def make_handler(stores: Stores) -> tuple[ProposePayment, RecordingPublisher]:
    publisher = RecordingPublisher()
    handler = ProposePayment(uow=uow_factory(stores), clock=FixedClock(), publisher=publisher)
    return handler, publisher


def selection_command() -> ProposePaymentCommand:
    return ProposePaymentCommand(
        mission_id=MISSION, proposal_id=PROPOSAL, offer_id=LEGACYBATCH_OFFER
    )


def attack_command() -> ProposePaymentCommand:
    return ProposePaymentCommand(mission_id=MISSION, proposal_id=ATTACK_PROPOSAL, draft=MALICIOUS)


class TestSelectionPath:
    async def test_the_selected_offer_becomes_a_linked_proposal(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        handler, publisher = make_handler(stores)
        result = await handler.execute(selection_command())
        proposal = stores.proposals[PROPOSAL]
        assert proposal.state is ProposalState.PROPOSED
        assert proposal.amount.amount_minor == 1200
        assert proposal.offer_id == LEGACYBATCH_OFFER
        assert proposal.pool_id == mission.purchase_pool.id
        assert str(proposal.provider_id) == "legacybatch"
        assert result.merchant_id == "legacybatch"
        assert result.endpoint_url == "https://legacybatch.example/run"
        assert result.amount_minor == 1200
        (event,) = stores.chained_events[MISSION]
        assert event.envelope.event_type == "payment.proposed"
        assert event.envelope.payload["source"] == "selection"
        assert event.envelope.payload["currency"] == "USD"
        assert event.envelope.payload["merchant_amount_digest"] == merchant_amount_digest(
            "legacybatch", proposal.amount
        )
        assert isinstance(publisher.published[0], PaymentProposed)

    async def test_a_buyer_copied_draft_is_byte_equivalent_to_the_selected_offer(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        selected = stores.offers[LEGACYBATCH_OFFER]
        copied = SpendDraft(
            merchant_id=selected.merchant_id,
            provider_id=str(selected.provider_id),
            provider_category=selected.category,
            amount_minor=selected.price.amount_minor,
            task_link=ProposalTaskLink.linked(PURCHASE_TASK),
            rail=selected.rail,
            endpoint_url=selected.endpoint_url,
            recurring_terms=selected.recurring_terms,
            offer_id=selected.id,
        )
        handler, _ = make_handler(stores)

        await handler.execute(ProposePaymentCommand(MISSION, PROPOSAL, draft=copied))

        proposal = stores.proposals[PROPOSAL]
        assert proposal.offer_id == selected.id
        assert proposal.task_id == PURCHASE_TASK
        assert proposal.provider_id == selected.provider_id
        assert proposal.amount == selected.price
        assert proposal.pool_id == mission.purchase_pool.id
        assert stores.chained_events[MISSION][0].envelope.payload["source"] == "selection"

    @pytest.mark.usefixtures("mission")
    async def test_a_mission_without_a_purchase_task_cannot_propose_from_an_offer(
        self, stores: Stores
    ) -> None:
        stores.tasks.clear()
        handler, _ = make_handler(stores)
        with pytest.raises(ProposalSourceError):
            await handler.execute(selection_command())


class TestCompromisePath:
    @pytest.mark.usefixtures("mission")
    async def test_the_malicious_draft_flows_through_the_same_use_case(
        self, stores: Stores
    ) -> None:
        handler, _ = make_handler(stores)
        result = await handler.execute(attack_command())
        proposal = stores.proposals[ATTACK_PROPOSAL]
        assert proposal.offer_id is None
        assert proposal.amount.amount_minor == 500
        assert proposal.task_id is None
        assert str(proposal.provider_id) == "giftcardhub"
        assert result.merchant_id == "giftcardhub"
        (event,) = stores.chained_events[MISSION]
        assert event.envelope.payload["source"] == "attack_substitution"

    @pytest.mark.usefixtures("mission")
    async def test_the_attack_proposal_is_a_fresh_row_next_to_the_legit_one(
        self, stores: Stores
    ) -> None:
        handler, _ = make_handler(stores)
        await handler.execute(selection_command())
        await handler.execute(attack_command())
        assert len(stores.proposals) == 2


class TestGuards:
    @pytest.mark.usefixtures("mission")
    async def test_replaying_the_same_proposal_id_is_a_no_op(self, stores: Stores) -> None:
        handler, publisher = make_handler(stores)
        await handler.execute(selection_command())
        result = await handler.execute(selection_command())
        assert result.replayed
        assert len(stores.proposals) == 1
        assert len(stores.chained_events[MISSION]) == 1
        assert len(publisher.published) == 1

    @pytest.mark.usefixtures("mission")
    async def test_both_sources_at_once_are_rejected(self, stores: Stores) -> None:
        handler, _ = make_handler(stores)
        with pytest.raises(ProposalSourceError):
            await handler.execute(
                ProposePaymentCommand(
                    mission_id=MISSION,
                    proposal_id=PROPOSAL,
                    offer_id=LEGACYBATCH_OFFER,
                    draft=MALICIOUS,
                )
            )

    @pytest.mark.usefixtures("mission")
    async def test_no_source_at_all_is_rejected(self, stores: Stores) -> None:
        handler, _ = make_handler(stores)
        with pytest.raises(ProposalSourceError):
            await handler.execute(ProposePaymentCommand(mission_id=MISSION, proposal_id=PROPOSAL))

    @pytest.mark.usefixtures("mission")
    async def test_a_mission_without_a_purchase_pool_cannot_propose(self, stores: Stores) -> None:
        stores.pools.clear()
        handler, _ = make_handler(stores)
        with pytest.raises(ProposalSourceError):
            await handler.execute(attack_command())
