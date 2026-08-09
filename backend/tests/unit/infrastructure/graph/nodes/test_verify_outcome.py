"""verify_outcome node: mapping and missing-state guards."""

import dataclasses
from uuid import UUID

import pytest

from procuregraph.application.verification.verify_outcome import VerificationOutcome
from procuregraph.domain.shared.quality import BasisPoints
from procuregraph.infrastructure.graph.errors import MissingStateError
from procuregraph.infrastructure.graph.nodes.verify_outcome import make_verify_outcome
from tests.unit.infrastructure.graph.conftest import make_harness, mission_input

TASK = "00000000-0000-0000-0000-0000000000cc"
ATTEMPT = "00000000-0000-0000-0000-0000000000bb"
VERIFICATION = UUID(int=0xDD)


class StubVerify:
    def __init__(self, outcome: VerificationOutcome) -> None:
        self.outcome = outcome

    async def execute(self, command):
        del command
        return self.outcome


def node_with(outcome: VerificationOutcome):
    harness = make_harness()
    harness.container = dataclasses.replace(harness.container, verify_outcome=StubVerify(outcome))
    return make_verify_outcome(harness.container)


def verified_state():
    state = mission_input()
    state["purchase_task_id"] = TASK
    state["active_attempt_id"] = ATTEMPT
    return state


async def test_a_passing_verification_records_the_quality() -> None:
    outcome = VerificationOutcome(
        passed=True,
        quality=BasisPoints(9640),
        elapsed_ms=161_000,
        reason="verified",
        verification_id=VERIFICATION,
    )
    update = await node_with(outcome)(verified_state())
    assert update == {"verification_passed": True, "verification_id": str(VERIFICATION)}


async def test_a_failed_invocation_has_no_quality() -> None:
    outcome = VerificationOutcome(
        passed=False,
        quality=None,
        elapsed_ms=None,
        reason="timeout",
        verification_id=VERIFICATION,
    )
    update = await node_with(outcome)(verified_state())
    assert update == {"verification_passed": False, "verification_id": str(VERIFICATION)}


async def test_missing_task_or_attempt_fails_loudly() -> None:
    outcome = VerificationOutcome(
        passed=True,
        quality=None,
        elapsed_ms=None,
        reason="x",
        verification_id=VERIFICATION,
    )
    node = node_with(outcome)
    with pytest.raises(MissingStateError):
        await node(mission_input())
    state = mission_input()
    state["purchase_task_id"] = TASK
    with pytest.raises(MissingStateError):
        await node(state)


async def test_missing_persisted_verification_id_fails_loudly() -> None:
    outcome = VerificationOutcome(passed=True, quality=None, elapsed_ms=None, reason="x")
    with pytest.raises(RuntimeError, match="persist"):
        await node_with(outcome)(verified_state())
