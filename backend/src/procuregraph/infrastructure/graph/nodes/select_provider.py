"""Node: select_provider — the deterministic scorer decides; the graph just routes."""

from __future__ import annotations

from uuid import UUID

from procuregraph.application.graph_contract import MissionId
from procuregraph.application.procurement.select_provider import SelectProviderCommand
from procuregraph.infrastructure.graph.container import GraphContainer
from procuregraph.infrastructure.graph.state import (
    MissionState,
    NodeFn,
    NodeUpdate,
    mission_uuid,
)


def make_select_provider(container: GraphContainer) -> NodeFn:
    async def select_provider(state: MissionState) -> NodeUpdate:
        source_mission = state.get("reused_evidence_source_mission_id")
        reused_ids = state.get("reused_audition_ids_by_provider", {})
        result = await container.select_provider.execute(
            SelectProviderCommand(
                mission_id=MissionId(mission_uuid(state)),
                config=container.config.scoring,
                reused_source_mission_id=(
                    MissionId(UUID(source_mission)) if source_mission is not None else None
                ),
                reused_audition_ids=tuple(
                    UUID(audition_id) for _, audition_id in sorted(reused_ids.items())
                ),
            )
        )
        winner = result.outcome.winner
        if winner is None:
            return {"selected_offer_id": None, "terminal_reason": "no_feasible_provider"}
        return {
            "selected_offer_id": str(winner.offer_id),
            "purchase_task_id": str(result.purchase_task_id),
        }

    return select_provider
