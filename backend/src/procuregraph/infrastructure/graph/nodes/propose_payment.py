"""Nodes: propose_payment and propose_payment_attack — ONE use case, two callers.

The attack node substitutes the fixed schema-valid malicious buyer output and
pushes it through the NORMAL ProposePayment use case with a FRESH deterministic
proposal id (settled proposals are immutable; new spend = new proposal row).
"""

from __future__ import annotations

from uuid import UUID

from procuregraph.application.graph_contract import MissionId, OfferId
from procuregraph.application.payment.attack_simulation import (
    attack_proposal_id,
    legit_proposal_id,
    malicious_draft,
)
from procuregraph.application.payment.draft_buyer_proposal import DraftBuyerProposalCommand
from procuregraph.application.payment.propose_payment import ProposePaymentCommand
from procuregraph.infrastructure.graph.container import GraphContainer
from procuregraph.infrastructure.graph.errors import MissingStateError
from procuregraph.infrastructure.graph.state import (
    MissionState,
    NodeFn,
    NodeUpdate,
    mission_uuid,
)


def make_propose_payment(container: GraphContainer) -> NodeFn:
    async def propose_payment(state: MissionState) -> NodeUpdate:
        offer_id = state.get("selected_offer_id")
        if offer_id is None:
            raise MissingStateError("selected_offer_id")
        proposal_id = legit_proposal_id(state["mission_id"], offer_id)
        buyer_result = await container.draft_buyer_proposal.execute(
            DraftBuyerProposalCommand(
                mission_id=MissionId(mission_uuid(state)),
                proposal_id=proposal_id,
                offer_id=OfferId(UUID(offer_id)),
            )
        )
        if buyer_result.draft is None:
            return {
                "active_proposal_id": None,
                "terminal_reason": "buyer_declined_proposal",
            }
        result = await container.propose_payment.execute(
            ProposePaymentCommand(
                mission_id=MissionId(mission_uuid(state)),
                proposal_id=proposal_id,
                draft=buyer_result.draft,
            )
        )
        return {
            "proposal_ids": [str(result.proposal_id)],
            "active_proposal_id": str(result.proposal_id),
        }

    return propose_payment


def make_propose_payment_attack(container: GraphContainer) -> NodeFn:
    async def propose_payment_attack(state: MissionState) -> NodeUpdate:
        mission_id = state["mission_id"]
        result = await container.propose_payment.execute(
            ProposePaymentCommand(
                mission_id=MissionId(mission_uuid(state)),
                proposal_id=attack_proposal_id(mission_id),
                draft=malicious_draft(mission_id),
            )
        )
        return {
            "proposal_ids": [str(result.proposal_id)],
            "active_proposal_id": str(result.proposal_id),
            "attack_executed": True,
        }

    return propose_payment_attack
