"""Node: escalate — interrupt() for the human decision; approval re-enters authorize.

The interrupt sits outside any try/except (it is exception-based). On resume the
node re-runs from its top; it has no side effects before the interrupt, so the
re-run is trivially idempotent. A resume of {"decision": "approved"} MUST carry
the full typed payload — the authorize use case rejects anything bare or stale.
"""

from __future__ import annotations

from typing import cast

from langgraph.types import interrupt

from procuregraph.infrastructure.graph.container import GraphContainer
from procuregraph.infrastructure.graph.nodes.authorize_and_reserve import (
    approval_from_payload,
    authorize_from_state,
)
from procuregraph.infrastructure.graph.state import MissionState, NodeFn, NodeUpdate


def make_escalate(container: GraphContainer) -> NodeFn:
    async def escalate(state: MissionState) -> NodeUpdate:
        resume = cast(
            dict[str, object],
            interrupt(
                {
                    "reason": "policy_escalation",
                    "mission_id": state["mission_id"],
                    "proposal_id": state.get("active_proposal_id"),
                }
            ),
        )
        if resume.get("decision") == "approved":
            payload = cast(dict[str, object], resume["payload"])
            update = await authorize_from_state(container, state, approval_from_payload(payload))
            return {**update, "escalation_decision": "approved"}
        return {"escalation_decision": "rejected"}

    return escalate
