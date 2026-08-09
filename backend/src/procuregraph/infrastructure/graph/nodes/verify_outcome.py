"""Node: verify_outcome — the holdout run against the mandate's floor and deadline."""

from __future__ import annotations

from uuid import UUID

from procuregraph.application.graph_contract import AttemptId, MissionId, TaskId
from procuregraph.application.verification.verify_outcome import VerifyOutcomeCommand
from procuregraph.infrastructure.graph.container import GraphContainer
from procuregraph.infrastructure.graph.errors import MissingStateError
from procuregraph.infrastructure.graph.state import (
    MissionState,
    NodeFn,
    NodeUpdate,
    mission_uuid,
)


def make_verify_outcome(container: GraphContainer) -> NodeFn:
    async def verify_outcome(state: MissionState) -> NodeUpdate:
        task_id = state.get("purchase_task_id")
        attempt_id = state.get("active_attempt_id")
        if task_id is None:
            raise MissingStateError("purchase_task_id")
        if attempt_id is None:
            raise MissingStateError("active_attempt_id")
        outcome = await container.verify_outcome.execute(
            VerifyOutcomeCommand(
                mission_id=MissionId(mission_uuid(state)),
                task_id=TaskId(UUID(task_id)),
                attempt_id=AttemptId(UUID(attempt_id)),
                holdout_ref=container.config.holdout_ref,
            )
        )
        if outcome.verification_id is None:
            raise RuntimeError("verify_outcome did not persist its evidence artifact")
        return {
            "verification_passed": outcome.passed,
            "verification_id": str(outcome.verification_id),
        }

    return verify_outcome
