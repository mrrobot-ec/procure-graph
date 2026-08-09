"""Saga node: execute_payment — single attempt, no blind retry, timeout means UNKNOWN.

The claim (attempt + rail operation) commits BEFORE the external call inside the
use case, so a timeout here leaves a durable claim; the node catches ONLY timeout
classes (never broad) and routes to reconcile_rail_status via saga_outcome.
"""

from __future__ import annotations

from uuid import UUID

from langgraph.errors import NodeTimeoutError

from procuregraph.application.graph_contract import MissionId, PaymentId
from procuregraph.application.payment.execute_payment import ExecutePaymentCommand
from procuregraph.application.ports.x402_status import SettlementStatus
from procuregraph.infrastructure.graph.container import GraphContainer
from procuregraph.infrastructure.graph.errors import MissingStateError
from procuregraph.infrastructure.graph.state import (
    MissionState,
    NodeFn,
    NodeUpdate,
    mission_uuid,
)


def make_execute_payment(container: GraphContainer) -> NodeFn:
    async def execute_payment(state: MissionState) -> NodeUpdate:
        proposal_id = state.get("active_proposal_id")
        if proposal_id is None:
            raise MissingStateError("active_proposal_id")
        command = ExecutePaymentCommand(
            mission_id=MissionId(mission_uuid(state)),
            proposal_id=PaymentId(UUID(proposal_id)),
        )
        try:
            result = await container.execute_payment.execute(command)
        except (TimeoutError, NodeTimeoutError):
            return {"saga_outcome": "unknown"}
        if result.ambiguous or (
            result.submitted and result.settlement_status is not SettlementStatus.SETTLED
        ):
            saga_outcome = "unknown"
        elif result.submitted:
            saga_outcome = "ready_to_confirm"
        else:
            saga_outcome = "submit_failed"
        update: NodeUpdate = {
            "active_attempt_id": str(result.attempt_id),
            "saga_outcome": saga_outcome,
        }
        if result.provider_response_artifact_id is not None:
            update["provider_response_artifact_id"] = str(result.provider_response_artifact_id)
        return update

    return execute_payment
