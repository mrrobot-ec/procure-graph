"""MissionControlPort: typed escalation decisions and the pre-run demo switch."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Protocol

from procuregraph.domain.shared.ids import MissionId

if TYPE_CHECKING:
    from procuregraph.application.payment.authorize_and_reserve import ApprovalPayload


class MissionControlDisposition(StrEnum):
    """Expected decision/simulation command outcomes."""

    ACCEPTED = "accepted"
    NOT_FOUND = "not_found"
    CONFLICT = "conflict"


@dataclass(frozen=True, slots=True)
class MissionControlResult:
    """A typed control-operation result from the application binding."""

    disposition: MissionControlDisposition


class MissionControlPort(Protocol):
    """Applies decisions and simulation state without exposing graph internals."""

    async def approve(
        self, mission_id: MissionId, payload: ApprovalPayload
    ) -> MissionControlResult:
        """Submit one typed approval payload."""
        ...

    async def reject(self, mission_id: MissionId, payload: ApprovalPayload) -> MissionControlResult:
        """Submit one typed rejection payload."""
        ...

    async def set_attack_simulation(
        self, mission_id: MissionId, enabled: bool
    ) -> MissionControlResult:
        """Set the labeled simulation switch before mission execution."""
        ...
