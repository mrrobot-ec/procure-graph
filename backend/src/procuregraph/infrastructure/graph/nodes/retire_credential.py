"""Node: retire_credential — a topology-faithful marker; retirement already ran.

Credential retirement executes atomically inside confirm_settlement (design/02
§7 recipe 4: used→retired plus the claim-then-act retire call), so this node
only records that the mission's credential lifecycle is closed.
"""

from __future__ import annotations

from procuregraph.infrastructure.graph.state import MissionState, NodeFn, NodeUpdate


def make_retire_credential() -> NodeFn:
    async def retire_credential(state: MissionState) -> NodeUpdate:
        return {
            "credential_retired": True,
            "settled_proposal_id": state.get("settled_proposal_id")
            or state.get("active_proposal_id"),
        }

    return retire_credential
