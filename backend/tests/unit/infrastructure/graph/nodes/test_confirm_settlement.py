"""confirm_settlement node: settled mapping and the narrow timeout catch."""

import dataclasses

import pytest

from procuregraph.application.payment.confirm_settlement import (
    ConfirmSettlementResult,
)
from procuregraph.infrastructure.graph.errors import MissingStateError
from procuregraph.infrastructure.graph.nodes.confirm_settlement import (
    make_confirm_settlement,
)
from tests.unit.infrastructure.graph.conftest import make_harness, mission_input

ATTEMPT = "00000000-0000-0000-0000-0000000000bb"


class StubConfirm:
    def __init__(self, raises: Exception | None = None) -> None:
        self.raises = raises

    async def execute(self, command):
        del command
        if self.raises is not None:
            raise self.raises
        return ConfirmSettlementResult(settled=True)


def node_with(stub: StubConfirm):
    harness = make_harness()
    harness.container = dataclasses.replace(harness.container, confirm_settlement=stub)
    return make_confirm_settlement(harness.container)


def submitted_state():
    state = mission_input()
    state["active_attempt_id"] = ATTEMPT
    state["active_proposal_id"] = "p-1"
    return state


async def test_a_settlement_marks_the_saga_settled() -> None:
    update = await node_with(StubConfirm())(submitted_state())
    assert update == {"saga_outcome": "settled", "settled_proposal_id": "p-1"}


async def test_a_timeout_means_unknown() -> None:
    update = await node_with(StubConfirm(raises=TimeoutError()))(submitted_state())
    assert update == {"saga_outcome": "unknown"}


async def test_a_missing_attempt_fails_loudly() -> None:
    with pytest.raises(MissingStateError):
        await node_with(StubConfirm())(mission_input())


class RecordingConfirm(StubConfirm):
    """Captures the command so the explorer-link decision is observable."""

    def __init__(self) -> None:
        super().__init__()
        self.command = None

    async def execute(self, command):
        self.command = command
        return ConfirmSettlementResult(settled=True)


def node_recording(explorer_template: str):
    harness = make_harness()
    config = dataclasses.replace(harness.container.config, chain_explorer_tx_url=explorer_template)
    confirm = RecordingConfirm()
    container = dataclasses.replace(harness.container, confirm_settlement=confirm, config=config)
    return make_confirm_settlement(container), confirm


async def test_the_use_case_receives_the_configured_explorer_template() -> None:
    node, confirm = node_recording("https://explorer.example/tx/{tx}")
    await node(submitted_state())
    assert confirm.command.explorer_url_template == "https://explorer.example/tx/{tx}"


async def test_no_configured_explorer_means_no_link() -> None:
    node, confirm = node_recording("")
    await node(submitted_state())
    assert confirm.command.explorer_url_template is None
