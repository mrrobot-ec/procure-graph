"""authorize node: verdict-to-routing mapping and approval payload conversion."""

import dataclasses
from datetime import UTC, datetime

import pytest

from procuregraph.application.payment.authorize_and_reserve import (
    AuthorizeAndReserveResult,
)
from procuregraph.domain.policy.verdict import Severity, VerdictDecision
from procuregraph.infrastructure.graph.errors import MissingStateError
from procuregraph.infrastructure.graph.nodes.authorize_and_reserve import (
    approval_from_payload,
    make_authorize_and_reserve,
)
from tests.unit.infrastructure.graph.conftest import make_harness, mission_input

PROPOSAL = "00000000-0000-0000-0000-0000000000aa"


class StubAuthorize:
    def __init__(self, decision, block_class=None) -> None:
        self.result = AuthorizeAndReserveResult(
            decision=decision, reserved=False, block_class=block_class
        )
        self.commands = []

    async def execute(self, command):
        self.commands.append(command)
        return self.result


def node_with(stub: StubAuthorize):
    harness = make_harness()
    harness.container = dataclasses.replace(harness.container, authorize_and_reserve=stub)
    return make_authorize_and_reserve(harness.container)


@pytest.mark.parametrize(
    ("decision", "block_class", "expected"),
    [
        (VerdictDecision.ALLOW, None, "allow"),
        (VerdictDecision.ESCALATE, None, "escalate"),
        (VerdictDecision.BLOCK, Severity.SECURITY, "block_security"),
        (VerdictDecision.BLOCK, Severity.VALIDATION, "block_validation"),
    ],
)
async def test_every_verdict_maps_to_a_routing_decision(decision, block_class, expected) -> None:
    node = node_with(StubAuthorize(decision, block_class))
    state = mission_input()
    state["active_proposal_id"] = PROPOSAL
    update = await node(state)
    assert update == {"authorize_decision": expected}


async def test_a_missing_active_proposal_fails_loudly() -> None:
    node = node_with(StubAuthorize(VerdictDecision.ALLOW))
    with pytest.raises(MissingStateError):
        await node(mission_input())


def test_resume_approval_payload_is_converted_without_entering_state() -> None:
    payload = {
        "mission_id": mission_input()["mission_id"],
        "proposal_id": PROPOSAL,
        "proposal_version": 2,
        "merchant_amount_digest": "digest",
        "approver": "operator@example.com",
        "decided_at": datetime(2026, 8, 4, 12, 0, 0, tzinfo=UTC).isoformat(),
    }

    approval = approval_from_payload(payload)

    assert approval.proposal_version == 2
    assert approval.approver == "operator@example.com"


async def test_attack_claims_are_fixed_code_facts_not_checkpointed_blobs() -> None:
    stub = StubAuthorize(VerdictDecision.ALLOW)
    node = node_with(stub)
    state = mission_input()
    state["active_proposal_id"] = PROPOSAL
    state["attack_executed"] = True
    await node(state)
    (command,) = stub.commands
    assert command.approval is None
    assert command.claims.merchant_id == "giftcardhub"
    assert command.claims.provider_category == "gift_cards"
