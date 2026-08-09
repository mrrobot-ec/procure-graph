"""Graph node: prove a retired live card rejects a fresh issuer authorization."""

from __future__ import annotations

from procuregraph.application.graph_contract import MissionId
from procuregraph.infrastructure.graph.container import GraphContainer
from procuregraph.infrastructure.graph.state import MissionState, NodeFn, NodeUpdate, mission_uuid


def make_prove_card_retirement(container: GraphContainer) -> NodeFn:
    async def prove_card_retirement(state: MissionState) -> NodeUpdate:
        proven = await container.card_probes.prove_retirement(MissionId(mission_uuid(state)))
        return {"retirement_proven": proven}

    return prove_card_retirement


__all__ = ["make_prove_card_retirement"]
