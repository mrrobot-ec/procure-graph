"""discover_providers node: only plannable offer IDs reach the checkpoint."""

from procuregraph.infrastructure.graph.nodes.compile_mandate import make_compile_mandate
from procuregraph.infrastructure.graph.nodes.discover_providers import (
    make_discover_providers,
)
from tests.unit.infrastructure.graph.conftest import make_harness, mission_input


async def test_only_plannable_offer_ids_are_checkpointed() -> None:
    harness = make_harness()
    await make_compile_mandate(harness.container)(mission_input())
    update = await make_discover_providers(harness.container)(mission_input())
    assert set(update) == {"audition_offer_ids"}
    assert set(update["audition_offer_ids"]) == {
        str(offer.id) for offer in harness.stores.offers.values()
    }
