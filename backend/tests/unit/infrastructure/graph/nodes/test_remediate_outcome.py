"""remediate_outcome node: quality mapping and missing-state guard."""

import dataclasses

import pytest

from procuregraph.application.verification.remediate_outcome import (
    RemediateOutcomeResult,
    RemediationDecision,
)
from procuregraph.infrastructure.graph.errors import MissingStateError
from procuregraph.infrastructure.graph.nodes.remediate_outcome import (
    make_remediate_outcome,
)
from tests.unit.infrastructure.graph.conftest import make_harness, mission_input

TASK = "00000000-0000-0000-0000-0000000000cc"
VERIFICATION = "00000000-0000-0000-0000-0000000000dd"


class StubRemediate:
    def __init__(self) -> None:
        self.commands = []

    async def execute(self, command):
        self.commands.append(command)
        return RemediateOutcomeResult(decision=RemediationDecision.ACCEPT_DEGRADED)


async def test_the_decision_becomes_the_typed_terminal() -> None:
    stub = StubRemediate()
    harness = make_harness()
    harness.container = dataclasses.replace(harness.container, remediate_outcome=stub)
    node = make_remediate_outcome(harness.container)
    state = mission_input()
    state["purchase_task_id"] = TASK
    state["verification_id"] = VERIFICATION
    update = await node(state)
    assert update == {"terminal_reason": "remediated_accept_degraded"}
    assert str(stub.commands[0].verification_id) == VERIFICATION


async def test_a_missing_verification_id_fails_loudly() -> None:
    stub = StubRemediate()
    harness = make_harness()
    harness.container = dataclasses.replace(harness.container, remediate_outcome=stub)
    node = make_remediate_outcome(harness.container)
    state = mission_input()
    state["purchase_task_id"] = TASK
    with pytest.raises(MissingStateError, match="verification_id"):
        await node(state)


async def test_a_missing_task_fails_loudly() -> None:
    harness = make_harness()
    node = make_remediate_outcome(harness.container)
    with pytest.raises(MissingStateError):
        await node(mission_input())
