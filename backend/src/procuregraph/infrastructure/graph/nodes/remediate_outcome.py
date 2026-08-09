"""Node: remediate_outcome — degrade or fail; the purchase saga is unreachable from here."""

from __future__ import annotations

from uuid import UUID

from procuregraph.application.graph_contract import MissionId, TaskId
from procuregraph.application.verification.remediate_outcome import (
    RemediateOutcomeCommand,
)
from procuregraph.infrastructure.graph.container import GraphContainer
from procuregraph.infrastructure.graph.errors import MissingStateError
from procuregraph.infrastructure.graph.state import (
    MissionState,
    NodeFn,
    NodeUpdate,
    mission_uuid,
)


def make_remediate_outcome(container: GraphContainer) -> NodeFn:
    async def remediate_outcome(state: MissionState) -> NodeUpdate:
        task_id = state.get("purchase_task_id")
        if task_id is None:
            raise MissingStateError("purchase_task_id")
        verification_id = state.get("verification_id")
        if verification_id is None:
            raise MissingStateError("verification_id")
        result = await container.remediate_outcome.execute(
            RemediateOutcomeCommand(
                mission_id=MissionId(mission_uuid(state)),
                task_id=TaskId(UUID(task_id)),
                verification_id=UUID(verification_id),
            )
        )
        return {"terminal_reason": f"remediated_{result.decision.value}"}

    return remediate_outcome
