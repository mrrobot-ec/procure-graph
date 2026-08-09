"""Node: assess_evidence_quorum — typed terminal reasons when evidence is short."""

from __future__ import annotations

from procuregraph.application.graph_contract import MissionId
from procuregraph.application.procurement.assess_quorum import AssessQuorumCommand
from procuregraph.infrastructure.graph.container import GraphContainer
from procuregraph.infrastructure.graph.state import (
    MissionState,
    NodeFn,
    NodeUpdate,
    mission_uuid,
)


def make_assess_quorum(container: GraphContainer) -> NodeFn:
    async def assess_quorum(state: MissionState) -> NodeUpdate:
        assessment = await container.assess_quorum.execute(
            AssessQuorumCommand(
                mission_id=MissionId(mission_uuid(state)),
                minimum_evidence=container.config.minimum_evidence,
            )
        )
        if assessment.proceed:
            return {"quorum_proceed": True}
        reason = (
            "all_auditions_failed" if assessment.evidence_count == 0 else "insufficient_evidence"
        )
        return {"quorum_proceed": False, "terminal_reason": reason}

    return assess_quorum
