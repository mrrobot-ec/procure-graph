"""retire_credential node: the topology-faithful settlement marker."""

from procuregraph.infrastructure.graph.nodes.retire_credential import (
    make_retire_credential,
)
from tests.unit.infrastructure.graph.conftest import mission_input


async def test_the_settled_proposal_is_carried() -> None:
    node = make_retire_credential()
    state = mission_input()
    state["settled_proposal_id"] = "p-1"
    update = await node(state)
    assert update == {"credential_retired": True, "settled_proposal_id": "p-1"}


async def test_it_falls_back_to_the_active_proposal() -> None:
    node = make_retire_credential()
    state = mission_input()
    state["active_proposal_id"] = "p-2"
    update = await node(state)
    assert update["settled_proposal_id"] == "p-2"
