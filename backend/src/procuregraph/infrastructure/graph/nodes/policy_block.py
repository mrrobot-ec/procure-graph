"""Node: policy_block — a security block freezes the mission-scoped authority."""

from __future__ import annotations

from procuregraph.application.agents.freeze_agent import FreezeAgentCommand
from procuregraph.application.graph_contract import MissionId
from procuregraph.infrastructure.graph.container import GraphContainer
from procuregraph.infrastructure.graph.state import (
    MissionState,
    NodeFn,
    NodeUpdate,
    mission_uuid,
)


def make_policy_block(container: GraphContainer) -> NodeFn:
    async def policy_block(state: MissionState) -> NodeUpdate:
        if state.get("escalation_decision") == "rejected":
            return {"terminal_reason": "escalation_rejected"}
        if state.get("authorize_decision") == "block_security":
            await container.freeze_agent.execute(
                FreezeAgentCommand(
                    agent_id=container.config.agent_id,
                    mission_id=MissionId(mission_uuid(state)),
                    reason="security_block",
                )
            )
            return {"terminal_reason": "security_block"}
        return {"terminal_reason": "validation_reject"}

    return policy_block
