"""Node: compile_mandate — thin caller of the CompileMandate use case."""

from __future__ import annotations

from procuregraph.application.graph_contract import MissionId
from procuregraph.application.procurement.compile_mandate import CompileMandateCommand
from procuregraph.infrastructure.graph.container import GraphContainer
from procuregraph.infrastructure.graph.state import (
    MissionState,
    NodeFn,
    NodeUpdate,
    mission_uuid,
)


def make_compile_mandate(container: GraphContainer) -> NodeFn:
    async def compile_mandate(state: MissionState) -> NodeUpdate:
        result = await container.compile_mandate.execute(
            CompileMandateCommand(
                mission_id=MissionId(mission_uuid(state)),
                nl_request=None,
            )
        )
        if not result.compiled:
            return {"mandate_compiled": False, "terminal_reason": "validation_reject"}
        return {"mandate_compiled": True}

    return compile_mandate
