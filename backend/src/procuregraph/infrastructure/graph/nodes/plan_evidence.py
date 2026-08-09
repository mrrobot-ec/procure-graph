"""Node: plan_evidence — route paid auditions, verified reuse, or a typed exit."""

from __future__ import annotations

from procuregraph.application.graph_contract import EvidencePlanDecision, MissionId
from procuregraph.application.procurement.plan_evidence import PlanEvidenceCommand
from procuregraph.infrastructure.graph.container import GraphContainer
from procuregraph.infrastructure.graph.state import (
    MissionState,
    NodeFn,
    NodeUpdate,
    mission_uuid,
)


def make_plan_evidence(container: GraphContainer) -> NodeFn:
    async def plan_evidence(state: MissionState) -> NodeUpdate:
        result = await container.plan_evidence.execute(
            PlanEvidenceCommand(
                mission_id=MissionId(mission_uuid(state)),
                estimated_audition_seconds=container.config.estimated_audition_seconds,
                mode=container.config.evidence_planning_mode,
            )
        )
        decision = result.plan.decision
        update: NodeUpdate = {"evidence_plan_decision": decision.value}
        if result.reusable_evidence is not None:
            update["reused_evidence_source_mission_id"] = str(
                result.reusable_evidence.source_mission_id
            )
            update["reused_audition_ids_by_provider"] = {
                str(item.provider_id): str(item.audition_id)
                for item in result.reusable_evidence.auditions
            }
        if decision is EvidencePlanDecision.SKIP:
            update["terminal_reason"] = "no_auditions_planned"
        return update

    return plan_evidence
