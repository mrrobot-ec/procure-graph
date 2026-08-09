"""Saga node: confirm_settlement — reserved→spent exactly once; timeout means UNKNOWN."""

from __future__ import annotations

from uuid import UUID

from langgraph.errors import NodeTimeoutError

from procuregraph.application.graph_contract import AttemptId, MissionId
from procuregraph.application.payment.confirm_settlement import ConfirmSettlementCommand
from procuregraph.infrastructure.graph.container import GraphContainer
from procuregraph.infrastructure.graph.errors import MissingStateError
from procuregraph.infrastructure.graph.state import (
    MissionState,
    NodeFn,
    NodeUpdate,
    mission_uuid,
)


def make_confirm_settlement(container: GraphContainer) -> NodeFn:
    async def confirm_settlement(state: MissionState) -> NodeUpdate:
        attempt_id = state.get("active_attempt_id")
        if attempt_id is None:
            raise MissingStateError("active_attempt_id")
        command = ConfirmSettlementCommand(
            mission_id=MissionId(mission_uuid(state)),
            attempt_id=AttemptId(UUID(attempt_id)),
            explorer_url_template=container.config.chain_explorer_tx_url or None,
        )
        try:
            await container.confirm_settlement.execute(command)
        except (TimeoutError, NodeTimeoutError):
            return {"saga_outcome": "unknown"}
        return {
            "saga_outcome": "settled",
            "settled_proposal_id": state.get("active_proposal_id"),
        }

    return confirm_settlement
