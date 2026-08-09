"""Node: reconcile — the single terminal; typed reasons survive, balances are checked.

Missions that never compiled a mandate have nothing to reconcile; missions held
for manual review (settlement_unknown) stay open on purpose and skip the closing
use case (design/01 correction 8: never a silent release).
"""

from __future__ import annotations

from procuregraph.application.graph_contract import MissionId
from procuregraph.application.verification.reconcile import ReconcileCommand
from procuregraph.infrastructure.graph.container import GraphContainer
from procuregraph.infrastructure.graph.state import (
    MissionState,
    NodeFn,
    NodeUpdate,
    mission_uuid,
)

_MANUAL_REVIEW_REASONS = frozenset({"settlement_unknown", "settlement_mismatch"})


def make_reconcile(container: GraphContainer) -> NodeFn:
    async def reconcile(state: MissionState) -> NodeUpdate:
        reason = state.get("terminal_reason")
        if not state.get("mandate_compiled"):
            return {"terminal_reason": reason or "validation_reject"}
        if reason in _MANUAL_REVIEW_REASONS:
            return {"terminal_reason": reason}
        result = await container.reconcile.execute(
            ReconcileCommand(mission_id=MissionId(mission_uuid(state)))
        )
        if reason is not None:
            return {"terminal_reason": reason}
        return {"terminal_reason": "completed" if result.completed else "reconciliation_failed"}

    return reconcile
