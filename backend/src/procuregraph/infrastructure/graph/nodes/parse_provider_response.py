"""Node: parse_provider_response — live buyer flags untrusted checkout data only."""

from __future__ import annotations

from uuid import UUID

from procuregraph.application.graph_contract import MissionId, PaymentId
from procuregraph.application.verification.parse_provider_response import (
    ParseProviderResponseCommand,
)
from procuregraph.infrastructure.graph.container import GraphContainer
from procuregraph.infrastructure.graph.errors import MissingStateError
from procuregraph.infrastructure.graph.state import (
    MissionState,
    NodeFn,
    NodeUpdate,
    mission_uuid,
)


def make_parse_provider_response(container: GraphContainer) -> NodeFn:
    handler = container.parse_provider_response
    if handler is None:
        raise ValueError("parse_provider_response node requires its live buyer handler")

    async def parse_provider_response(state: MissionState) -> NodeUpdate:
        artifact_id = state.get("provider_response_artifact_id")
        if artifact_id is None:
            return {}
        proposal_id = state.get("active_proposal_id")
        if proposal_id is None:
            raise MissingStateError("active_proposal_id")
        result = await handler.execute(
            ParseProviderResponseCommand(
                mission_id=MissionId(mission_uuid(state)),
                proposal_id=PaymentId(UUID(proposal_id)),
                provider_response_artifact_id=UUID(artifact_id),
            )
        )
        return {"injection_flags": list(result.flags)}

    return parse_provider_response
