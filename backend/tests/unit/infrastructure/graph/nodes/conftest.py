"""Node-level fixtures: drive the harness to intermediate states cheaply."""

import pytest

from tests.unit.infrastructure.graph.conftest import (
    GraphHarness,
    make_harness,
    mission_input,
    run_collecting,
)


@pytest.fixture
def harness() -> GraphHarness:
    return make_harness()


async def settled_mission(harness: GraphHarness) -> dict:
    """Run the full happy path once; return the final state values."""
    _, state = await run_collecting(harness.graph(), mission_input())
    return state
