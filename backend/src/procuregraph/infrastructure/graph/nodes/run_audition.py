"""Node: run_audition — one Send branch per planned audition, typed results only."""

from __future__ import annotations

from uuid import UUID

from procuregraph.application.graph_contract import MissionId, OfferId
from procuregraph.application.procurement.run_audition import (
    AuditionFailure,
    RunAuditionCommand,
)
from procuregraph.infrastructure.graph.container import GraphContainer
from procuregraph.infrastructure.graph.state import (
    AuditionNodeFn,
    AuditionPacket,
    NodeUpdate,
    mission_uuid,
)


def make_run_audition(container: GraphContainer) -> AuditionNodeFn:
    async def run_audition(state: AuditionPacket) -> NodeUpdate:
        result = await container.run_audition.execute(
            RunAuditionCommand(
                mission_id=MissionId(mission_uuid(state)),
                offer_id=OfferId(UUID(state["audition_offer_id"])),
                dataset_ref=container.config.dataset_ref,
            )
        )
        if isinstance(result, AuditionFailure):
            return {"failed_audition_provider_ids": [str(result.provider_id)]}
        return {"audition_ids_by_provider": {str(result.provider_id): str(result.evidence_id)}}

    return run_audition
