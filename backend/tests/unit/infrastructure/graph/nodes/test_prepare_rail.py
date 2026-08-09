"""prepare_rail node: thin call-through and the missing-state guard."""

import dataclasses

import pytest

from procuregraph.infrastructure.graph.errors import MissingStateError
from procuregraph.infrastructure.graph.nodes.prepare_rail import make_prepare_rail
from tests.unit.infrastructure.graph.conftest import make_harness, mission_input


async def test_a_missing_active_proposal_fails_loudly() -> None:
    harness = make_harness()
    node = make_prepare_rail(harness.container)
    with pytest.raises(MissingStateError):
        await node(mission_input())


async def test_the_node_returns_no_state_change() -> None:
    class StubPrepare:
        def __init__(self) -> None:
            self.commands = []

        async def execute(self, command):
            self.commands.append(command)

    stub = StubPrepare()
    harness = make_harness()
    harness.container = dataclasses.replace(harness.container, prepare_rail=stub)
    node = make_prepare_rail(harness.container)
    state = mission_input()
    state["active_proposal_id"] = "00000000-0000-0000-0000-0000000000aa"
    assert await node(state) == {}
    assert str(stub.commands[0].proposal_id).endswith("00aa")
