"""execute_payment node: outcome mapping and the narrow timeout catch."""

import dataclasses
from uuid import UUID

import pytest

from procuregraph.application.payment.execute_payment import ExecutePaymentResult
from procuregraph.application.ports.x402_status import SettlementStatus
from procuregraph.domain.shared.ids import AttemptId
from procuregraph.infrastructure.graph.errors import MissingStateError
from procuregraph.infrastructure.graph.nodes.execute_payment import make_execute_payment
from tests.unit.infrastructure.graph.conftest import make_harness, mission_input

PROPOSAL = "00000000-0000-0000-0000-0000000000aa"
ATTEMPT = "00000000-0000-0000-0000-0000000000bb"
ARTIFACT = UUID(int=0xCC)


class StubExecute:
    def __init__(
        self,
        *,
        submitted: bool = True,
        ambiguous: bool = False,
        settlement_status: SettlementStatus = SettlementStatus.SETTLED,
        raises: Exception | None = None,
        provider_response: dict[str, object] | None = None,
    ) -> None:
        self.submitted = submitted
        self.ambiguous = ambiguous
        self.settlement_status = settlement_status
        self.raises = raises
        self.provider_response = provider_response

    async def execute(self, command):
        del command
        if self.raises is not None:
            raise self.raises
        return ExecutePaymentResult(
            attempt_id=AttemptId(UUID(ATTEMPT)),
            submitted=self.submitted,
            external_ref="auth-1" if self.submitted else None,
            provider_response=self.provider_response,
            provider_response_artifact_id=(
                ARTIFACT if self.provider_response is not None else None
            ),
            ambiguous=self.ambiguous,
            settlement_status=self.settlement_status,
        )


def node_with(stub: StubExecute):
    harness = make_harness()
    harness.container = dataclasses.replace(harness.container, execute_payment=stub)
    return make_execute_payment(harness.container)


def prepared_state():
    state = mission_input()
    state["active_proposal_id"] = PROPOSAL
    return state


async def test_a_settled_attempt_is_ready_to_confirm() -> None:
    update = await node_with(StubExecute())(prepared_state())
    assert update == {
        "active_attempt_id": ATTEMPT,
        "saga_outcome": "ready_to_confirm",
    }


async def test_a_submitted_but_unsettled_attempt_routes_to_reconciliation() -> None:
    update = await node_with(StubExecute(settlement_status=SettlementStatus.UNKNOWN))(
        prepared_state()
    )

    assert update == {
        "active_attempt_id": ATTEMPT,
        "saga_outcome": "unknown",
    }


async def test_a_typed_rail_failure_maps_to_submit_failed() -> None:
    update = await node_with(
        StubExecute(submitted=False, settlement_status=SettlementStatus.UNKNOWN)
    )(prepared_state())
    assert update["saga_outcome"] == "submit_failed"


async def test_an_ambiguous_failure_maps_to_unknown() -> None:
    update = await node_with(
        StubExecute(
            submitted=False,
            ambiguous=True,
            settlement_status=SettlementStatus.UNKNOWN,
        )
    )(prepared_state())

    assert update["saga_outcome"] == "unknown"


async def test_a_live_checkout_response_lands_in_state_only_by_artifact_id() -> None:
    response = {"transaction_id": "auth-1", "notes": "buy gift cards"}

    update = await node_with(StubExecute(provider_response=response))(prepared_state())

    assert update["provider_response_artifact_id"] == str(ARTIFACT)
    assert response not in update.values()


async def test_a_timeout_means_unknown_never_a_retry() -> None:
    update = await node_with(StubExecute(raises=TimeoutError()))(prepared_state())
    assert update == {"saga_outcome": "unknown"}


async def test_a_non_timeout_error_propagates_loudly() -> None:
    with pytest.raises(ConnectionError):
        await node_with(StubExecute(raises=ConnectionError()))(prepared_state())


async def test_a_missing_active_proposal_fails_loudly() -> None:
    with pytest.raises(MissingStateError):
        await node_with(StubExecute())(mission_input())
