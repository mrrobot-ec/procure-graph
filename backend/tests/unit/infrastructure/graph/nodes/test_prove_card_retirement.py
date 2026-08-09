"""prove_card_retirement node: issuer proof is an explicit graph beat."""

from procuregraph.infrastructure.graph.nodes.prove_card_retirement import (
    make_prove_card_retirement,
)
from tests.unit.infrastructure.graph.conftest import GRAPH_MISSION, make_harness


async def test_the_node_records_success_from_the_application_use_case() -> None:
    harness = make_harness()
    node = make_prove_card_retirement(harness.container)

    update = await node({"mission_id": GRAPH_MISSION})

    assert update == {"retirement_proven": True}
    assert harness.stores.call_log == ["card_probes.prove_retirement"]
