"""reconcile_rail_status node: branch mapping and attempt-id recovery."""

import dataclasses

import pytest

from procuregraph.application.payment.reconcile_rail_status import (
    ReconcileBranch,
    ReconcileRailStatusResult,
)
from procuregraph.infrastructure.graph.errors import MissingStateError
from procuregraph.infrastructure.graph.nodes.reconcile_rail_status import (
    make_reconcile_rail_status,
)
from tests.unit.infrastructure.graph.conftest import make_harness, mission_input

ATTEMPT = "00000000-0000-0000-0000-0000000000bb"


class StubReconcile:
    def __init__(self, branch: ReconcileBranch) -> None:
        self.branch = branch

    async def execute(self, command):
        del command
        return ReconcileRailStatusResult(branch=self.branch)


def node_with(branch: ReconcileBranch):
    harness = make_harness()
    harness.container = dataclasses.replace(
        harness.container, reconcile_rail_status=StubReconcile(branch)
    )
    return make_reconcile_rail_status(harness.container)


def reconciling_state():
    state = mission_input()
    state["active_attempt_id"] = ATTEMPT
    state["active_proposal_id"] = "p-1"
    return state


@pytest.mark.parametrize(
    ("branch", "terminal"),
    [
        (ReconcileBranch.COMPENSATED, "compensated"),
        (ReconcileBranch.HELD_UNKNOWN, "settlement_unknown"),
        (ReconcileBranch.SECURITY_INCIDENT, "settlement_mismatch"),
    ],
)
async def test_non_confirmed_branches_set_their_typed_terminal(
    branch: ReconcileBranch, terminal: str
) -> None:
    update = await node_with(branch)(reconciling_state())
    assert update["rail_reconciliation"] == branch.value
    assert update["terminal_reason"] == terminal


async def test_the_confirmed_branch_marks_the_settled_proposal() -> None:
    update = await node_with(ReconcileBranch.CONFIRMED)(reconciling_state())
    assert update["rail_reconciliation"] == "confirmed"
    assert update["settled_proposal_id"] == "p-1"
    assert "terminal_reason" not in update


async def test_recovery_without_attempt_or_proposal_fails_loudly() -> None:
    node = node_with(ReconcileBranch.HELD_UNKNOWN)
    with pytest.raises(MissingStateError):
        await node(mission_input())
