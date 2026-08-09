"""Node: record_injection_flag — the ledger write that MUST precede the gate.

Interrupt-adjacent nodes re-run on resume (design/01 correction 6), so this
side effect lives in its own node whose checkpoint commits (durability sync)
before demo_attack_gate ever runs. Flags-only: no proposal is ever created here.
"""

from __future__ import annotations

from procuregraph.application.graph_contract import MissionId
from procuregraph.application.verification.record_injection_flags import (
    RecordInjectionFlagsCommand,
    injection_flags_command_id,
)
from procuregraph.infrastructure.graph.container import GraphContainer
from procuregraph.infrastructure.graph.state import (
    MissionState,
    NodeFn,
    NodeUpdate,
    mission_uuid,
)


def make_record_injection_flag(container: GraphContainer) -> NodeFn:
    async def record_injection_flag(state: MissionState) -> NodeUpdate:
        mission_id = MissionId(mission_uuid(state))
        await container.record_injection_flags.execute(
            RecordInjectionFlagsCommand(
                mission_id=mission_id,
                flags=tuple(state.get("injection_flags", [])),
                command_id=injection_flags_command_id(mission_id),
            )
        )
        return {}

    return record_injection_flag
