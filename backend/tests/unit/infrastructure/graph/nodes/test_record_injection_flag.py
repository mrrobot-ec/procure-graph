"""record_injection_flag node: the pre-gate ledger write."""

from uuid import UUID

from procuregraph.domain.shared.ids import MissionId
from procuregraph.infrastructure.graph.nodes.record_injection_flag import (
    make_record_injection_flag,
)
from tests.unit.infrastructure.graph.conftest import (
    GRAPH_MISSION,
    make_harness,
    mission_input,
)


async def test_flags_are_ledgered_before_the_gate() -> None:
    harness = make_harness()
    node = make_record_injection_flag(harness.container)
    state = mission_input(flags=("injection_suspected",))
    assert await node(state) == {}
    assert await node(state) == {}
    mission_id = MissionId(UUID(GRAPH_MISSION))
    assert harness.stores.ledger_types(mission_id) == ["injection.flagged"]
    assert harness.stores.chained_events[mission_id][0].envelope.causation_id == (
        f"record-injection-flags:{mission_id}"
    )


async def test_no_flags_no_ledger_noise() -> None:
    harness = make_harness()
    node = make_record_injection_flag(harness.container)
    await node(mission_input())
    ledger = harness.stores.ledger_types(MissionId(UUID(GRAPH_MISSION)))
    assert "injection.flagged" not in ledger
