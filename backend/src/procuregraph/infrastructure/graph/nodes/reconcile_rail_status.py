"""Node: reconcile_rail_status — the four-way branch; unknown NEVER auto-compensates.

If the timeout window swallowed the attempt id before it reached state, the node
first replays execute_payment with the SAME durable idempotency key: the replay
path returns the committed attempt without a second rail call (claim-then-act),
which is exactly the "same durable operation id, exact persisted payload" rule.
"""

from __future__ import annotations

from uuid import UUID

from procuregraph.application.graph_contract import AttemptId, MissionId, PaymentId
from procuregraph.application.payment.execute_payment import ExecutePaymentCommand
from procuregraph.application.payment.reconcile_rail_status import (
    ReconcileBranch,
    ReconcileRailStatusCommand,
)
from procuregraph.infrastructure.graph.container import GraphContainer
from procuregraph.infrastructure.graph.errors import MissingStateError
from procuregraph.infrastructure.graph.state import (
    MissionState,
    NodeFn,
    NodeUpdate,
    mission_uuid,
)

_TERMINAL_BY_BRANCH = {
    ReconcileBranch.COMPENSATED: "compensated",
    ReconcileBranch.HELD_UNKNOWN: "settlement_unknown",
    ReconcileBranch.SECURITY_INCIDENT: "settlement_mismatch",
}


def make_reconcile_rail_status(container: GraphContainer) -> NodeFn:
    async def reconcile_rail_status(state: MissionState) -> NodeUpdate:
        attempt_id = state.get("active_attempt_id")
        if attempt_id is None:
            attempt_id = await _recover_attempt_id(container, state)
        result = await container.reconcile_rail_status.execute(
            ReconcileRailStatusCommand(
                mission_id=MissionId(mission_uuid(state)),
                attempt_id=AttemptId(UUID(attempt_id)),
                agent_id=container.config.agent_id,
            )
        )
        update: NodeUpdate = {
            "rail_reconciliation": result.branch.value,
            "active_attempt_id": attempt_id,
        }
        if result.branch is ReconcileBranch.CONFIRMED:
            update["settled_proposal_id"] = state.get("active_proposal_id")
        else:
            update["terminal_reason"] = _TERMINAL_BY_BRANCH[result.branch]
        return update

    return reconcile_rail_status


async def _recover_attempt_id(container: GraphContainer, state: MissionState) -> str:
    proposal_id = state.get("active_proposal_id")
    if proposal_id is None:
        raise MissingStateError("active_proposal_id")
    replay = await container.execute_payment.execute(
        ExecutePaymentCommand(
            mission_id=MissionId(mission_uuid(state)),
            proposal_id=PaymentId(UUID(proposal_id)),
        )
    )
    return str(replay.attempt_id)
