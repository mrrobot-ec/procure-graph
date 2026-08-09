"""demo_attack_gate node: a pure read; routing is the router's job."""

from procuregraph.infrastructure.graph.nodes.demo_attack_gate import make_demo_attack_gate
from tests.unit.infrastructure.graph.conftest import mission_input


async def test_the_gate_changes_nothing() -> None:
    node = make_demo_attack_gate()
    assert await node(mission_input(attack=True)) == {}
