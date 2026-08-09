"""policy_block node: security freeze, validation terminal, escalation rejection."""

from procuregraph.domain.agents.status import AgentStatus
from procuregraph.infrastructure.graph.nodes.policy_block import make_policy_block
from tests.unit.infrastructure.graph.conftest import AGENT, make_harness, mission_input


async def test_a_security_block_freezes_the_agent() -> None:
    harness = make_harness()
    node = make_policy_block(harness.container)
    state = mission_input()
    state["authorize_decision"] = "block_security"
    update = await node(state)
    assert update == {"terminal_reason": "security_block"}
    assert harness.stores.agents[AGENT].status is AgentStatus.FROZEN


async def test_a_validation_block_never_freezes() -> None:
    harness = make_harness()
    node = make_policy_block(harness.container)
    state = mission_input()
    state["authorize_decision"] = "block_validation"
    update = await node(state)
    assert update == {"terminal_reason": "validation_reject"}
    assert harness.stores.agents[AGENT].status is AgentStatus.ACTIVE


async def test_an_escalation_rejection_is_its_own_terminal() -> None:
    harness = make_harness()
    node = make_policy_block(harness.container)
    state = mission_input()
    state["escalation_decision"] = "rejected"
    update = await node(state)
    assert update == {"terminal_reason": "escalation_rejected"}
    assert harness.stores.agents[AGENT].status is AgentStatus.ACTIVE
