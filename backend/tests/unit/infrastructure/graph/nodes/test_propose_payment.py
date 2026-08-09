"""propose nodes: state mapping, deterministic ids, attack marks execution."""

import dataclasses
from uuid import UUID

import pytest

from procuregraph.application.payment.draft_buyer_proposal import DraftBuyerProposalResult
from procuregraph.application.procurement.compile_mandate import CompileMandateCommand
from procuregraph.domain.shared.ids import MissionId
from procuregraph.infrastructure.graph.attack import attack_proposal_id
from procuregraph.infrastructure.graph.errors import MissingStateError
from procuregraph.infrastructure.graph.nodes.propose_payment import (
    make_propose_payment,
    make_propose_payment_attack,
)
from tests.unit.infrastructure.graph.conftest import (
    GRAPH_MISSION,
    make_harness,
    mission_input,
    run_collecting,
)


async def test_the_legit_node_requires_a_selection() -> None:
    harness = make_harness()
    node = make_propose_payment(harness.container)
    with pytest.raises(MissingStateError):
        await node(mission_input())


async def test_a_buyer_decline_creates_no_proposal_and_ends_the_path() -> None:
    class DecliningDraft:
        async def execute(self, _command) -> DraftBuyerProposalResult:
            return DraftBuyerProposalResult(None, ("authority_claim",))

    harness = make_harness()
    harness.container = dataclasses.replace(
        harness.container,
        draft_buyer_proposal=DecliningDraft(),  # type: ignore[arg-type]  # consumer stub
    )
    state = mission_input()
    state["selected_offer_id"] = "11111111-1111-4111-8111-111111111111"

    update = await make_propose_payment(harness.container)(state)

    assert update == {
        "active_proposal_id": None,
        "terminal_reason": "buyer_declined_proposal",
    }
    assert harness.stores.proposals == {}


async def test_the_attack_node_creates_the_fresh_malicious_proposal() -> None:
    harness = make_harness()
    await harness.container.compile_mandate.execute(
        CompileMandateCommand(
            MissionId(UUID(GRAPH_MISSION)),
            "Process 1,000 multilingual support tickets ...",
        )
    )
    await run_collecting(harness.graph(), mission_input())
    node = make_propose_payment_attack(harness.container)
    update = await node(mission_input())
    attack_id = str(attack_proposal_id(GRAPH_MISSION))
    assert update == {
        "active_proposal_id": attack_id,
        "attack_executed": True,
        "proposal_ids": [attack_id],
    }
