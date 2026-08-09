"""Saga node: prepare_rail — claim-then-act card issuance owned by the use case."""

from __future__ import annotations

from uuid import UUID

from procuregraph.application.graph_contract import MissionId, PaymentId
from procuregraph.application.payment.prepare_rail import PrepareRailCommand
from procuregraph.infrastructure.graph.container import GraphContainer
from procuregraph.infrastructure.graph.errors import MissingStateError
from procuregraph.infrastructure.graph.state import (
    MissionState,
    NodeFn,
    NodeUpdate,
    mission_uuid,
)


def make_prepare_rail(container: GraphContainer) -> NodeFn:
    async def prepare_rail(state: MissionState) -> NodeUpdate:
        proposal_id = state.get("active_proposal_id")
        if proposal_id is None:
            raise MissingStateError("active_proposal_id")
        await container.prepare_rail.execute(
            PrepareRailCommand(
                mission_id=MissionId(mission_uuid(state)),
                proposal_id=PaymentId(UUID(proposal_id)),
            )
        )
        return {}

    return prepare_rail
