"""Node: discover_providers — offers land as provider-keyed planner facts."""

from __future__ import annotations

from procuregraph.application.graph_contract import MissionId
from procuregraph.application.procurement.discover_providers import (
    DiscoverProvidersCommand,
)
from procuregraph.infrastructure.graph.container import GraphContainer
from procuregraph.infrastructure.graph.state import (
    MissionState,
    NodeFn,
    NodeUpdate,
    mission_uuid,
)


def make_discover_providers(container: GraphContainer) -> NodeFn:
    async def discover_providers(state: MissionState) -> NodeUpdate:
        result = await container.discover_providers.execute(
            DiscoverProvidersCommand(
                mission_id=MissionId(mission_uuid(state)),
                docs=container.config.provider_docs,
            )
        )
        return {
            "audition_offer_ids": [
                str(summary.offer_id)
                for summary in result.offers
                if container.rails.for_rail(summary.rail).audition_evidence_class(
                    summary.trial_endpoint_url
                )
                is not None
            ]
        }

    return discover_providers
