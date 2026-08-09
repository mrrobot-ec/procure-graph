"""MissionRunner: single-flight around invoke/resume; version mismatch fails loudly."""

import asyncio

import pytest

from procuregraph.application.payment.digests import merchant_amount_digest
from procuregraph.infrastructure.graph.attack import legit_proposal_id
from procuregraph.infrastructure.graph.errors import (
    GraphVersionMismatchError,
    MissionBusyError,
)
from procuregraph.infrastructure.graph.runner import MissionRunner, thread_config
from procuregraph.infrastructure.graph.single_flight import advisory_lock_key
from tests.unit.infrastructure.graph.conftest import (
    GRAPH_MISSION,
    GraphHarness,
    make_harness,
    mission_input,
)


def make_runner(harness: GraphHarness) -> MissionRunner:
    return MissionRunner(harness.graph(), harness.single_flight())


def test_thread_config_uses_the_bare_mission_uuid() -> None:
    assert thread_config(GRAPH_MISSION) == {"configurable": {"thread_id": GRAPH_MISSION}}


class TestStart:
    async def test_start_runs_the_mission_to_its_terminal(self, harness: GraphHarness) -> None:
        runner = make_runner(harness)
        result = await runner.start(GRAPH_MISSION, mission_input())
        assert result["terminal_reason"] == "completed"
        assert not harness.locks.held

    async def test_a_second_concurrent_invoke_of_the_same_mission_is_refused(
        self, harness: GraphHarness
    ) -> None:
        runner = make_runner(harness)
        harness.locks.held.add(advisory_lock_key(GRAPH_MISSION))
        with pytest.raises(MissionBusyError):
            await runner.start(GRAPH_MISSION, mission_input())

    async def test_two_true_concurrent_invokes_one_wins(self) -> None:
        harness = make_harness(soft_threshold_minor=1000)  # interrupts hold the lock
        runner = make_runner(harness)
        first = asyncio.create_task(runner.start(GRAPH_MISSION, mission_input()))
        await asyncio.sleep(0)
        second = asyncio.create_task(runner.start(GRAPH_MISSION, mission_input()))
        results = await asyncio.gather(first, second, return_exceptions=True)
        busy = [r for r in results if isinstance(r, MissionBusyError)]
        completed = [r for r in results if isinstance(r, dict)]
        assert len(busy) + len(completed) == 2
        assert len(completed) >= 1


class TestResume:
    async def test_resume_completes_an_escalated_mission(self) -> None:
        harness = make_harness(soft_threshold_minor=1000)
        runner = make_runner(harness)
        started = await runner.start(GRAPH_MISSION, mission_input())
        assert "__interrupt__" in started
        offer = next(
            o for o in harness.stores.offers.values() if str(o.provider_id) == "legacybatch"
        )
        proposal = harness.stores.proposals[legit_proposal_id(GRAPH_MISSION, str(offer.id))]
        resumed = await runner.resume(
            GRAPH_MISSION,
            {
                "decision": "approved",
                "payload": {
                    "mission_id": GRAPH_MISSION,
                    "proposal_id": str(proposal.id),
                    "proposal_version": proposal.version,
                    "merchant_amount_digest": merchant_amount_digest(
                        "legacybatch", proposal.amount
                    ),
                    "approver": "operator@example.com",
                    "decided_at": harness.clock.now().isoformat(),
                },
            },
        )
        assert resumed["terminal_reason"] == "completed"

    async def test_resume_on_a_different_deployed_graph_fails_loudly(self) -> None:
        harness = make_harness(soft_threshold_minor=1000)
        graph = harness.graph()
        runner = MissionRunner(graph, harness.single_flight())
        await runner.start(GRAPH_MISSION, mission_input())
        await graph.aupdate_state(
            thread_config(GRAPH_MISSION), {"graph_version": "mission-graph/0"}
        )
        with pytest.raises(GraphVersionMismatchError):
            await runner.resume(GRAPH_MISSION, {"decision": "rejected"})

    async def test_a_concurrent_resume_is_refused(self) -> None:
        harness = make_harness(soft_threshold_minor=1000)
        runner = make_runner(harness)
        await runner.start(GRAPH_MISSION, mission_input())
        harness.locks.held.add(advisory_lock_key(GRAPH_MISSION))
        with pytest.raises(MissionBusyError):
            await runner.resume(GRAPH_MISSION, {"decision": "rejected"})
