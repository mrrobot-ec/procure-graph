"""Escalation resumes directly through the full gate without checkpointing approval."""

import dataclasses
from datetime import UTC, datetime

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from procuregraph.application.payment.authorize_and_reserve import AuthorizeAndReserveResult
from procuregraph.domain.policy.verdict import VerdictDecision
from procuregraph.infrastructure.graph.nodes.escalate import make_escalate
from procuregraph.infrastructure.graph.state import MissionState
from tests.unit.infrastructure.graph.conftest import GRAPH_MISSION, config_for, make_harness

PROPOSAL = "00000000-0000-0000-0000-0000000000aa"


class StubAuthorize:
    def __init__(self) -> None:
        self.commands = []

    async def execute(self, command):
        self.commands.append(command)
        return AuthorizeAndReserveResult(VerdictDecision.ALLOW, reserved=True)


def tiny_graph():
    stub = StubAuthorize()
    harness = make_harness()
    container = dataclasses.replace(harness.container, authorize_and_reserve=stub)
    builder = StateGraph(MissionState)
    builder.add_node("escalate", make_escalate(container))
    builder.add_edge(START, "escalate")
    builder.add_edge("escalate", END)
    return builder.compile(checkpointer=InMemorySaver()), stub


def inputs() -> MissionState:
    return {
        "mission_id": GRAPH_MISSION,
        "active_proposal_id": PROPOSAL,
    }


async def test_the_interrupt_surfaces_the_escalation_context() -> None:
    graph, _stub = tiny_graph()
    out = await graph.ainvoke(inputs(), config_for())
    payload = out["__interrupt__"][0].value
    assert payload["reason"] == "policy_escalation"
    assert payload["mission_id"] == GRAPH_MISSION
    assert payload["proposal_id"] == PROPOSAL


async def test_an_approved_resume_reauthorizes_without_checkpointing_the_payload() -> None:
    graph, stub = tiny_graph()
    await graph.ainvoke(inputs(), config_for())
    out = await graph.ainvoke(
        Command(
            resume={
                "decision": "approved",
                "payload": {
                    "mission_id": GRAPH_MISSION,
                    "proposal_id": PROPOSAL,
                    "proposal_version": 2,
                    "merchant_amount_digest": "digest",
                    "approver": "op",
                    "decided_at": datetime(2026, 8, 4, 12, tzinfo=UTC).isoformat(),
                },
            }
        ),
        config_for(),
    )
    assert out["escalation_decision"] == "approved"
    assert out["authorize_decision"] == "allow"
    assert "pending_approval" not in out
    assert stub.commands[0].approval is not None


async def test_a_rejected_resume_clears_the_approval() -> None:
    graph, stub = tiny_graph()
    await graph.ainvoke(inputs(), config_for())
    out = await graph.ainvoke(Command(resume={"decision": "rejected"}), config_for())
    assert out["escalation_decision"] == "rejected"
    assert "pending_approval" not in out
    assert stub.commands == []


async def test_a_bare_approved_true_resume_fails_loudly() -> None:
    graph, _stub = tiny_graph()
    await graph.ainvoke(inputs(), config_for())
    with pytest.raises(KeyError):
        await graph.ainvoke(Command(resume={"decision": "approved"}), config_for())
