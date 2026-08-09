"""Node: demo_attack_gate — reads the mission's attack_simulation input, nothing else.

The gate is a reachable node (no update_state tricks); its router decides
between the simulate branch and reconcile. The ledger write happened in
record_injection_flag, whose checkpoint committed before this node ran.
"""

from __future__ import annotations

from procuregraph.infrastructure.graph.state import MissionState, NodeFn, NodeUpdate


def make_demo_attack_gate() -> NodeFn:
    async def demo_attack_gate(state: MissionState) -> NodeUpdate:
        del state
        return {}

    return demo_attack_gate
