"""SpendGrant entity and the effective-grant precedence (mission-scoped > org-level).

Grants are separate human-approved records; agents start with zero spend
capability (design/04 Layer 6).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from procuregraph.domain.agents.errors import AlreadyRevokedError, InvalidGrantError
from procuregraph.domain.shared.ids import AgentId, GrantId, MissionId
from procuregraph.domain.shared.money import Money


@dataclass(eq=False)
class SpendGrant:
    """A human-approved spend envelope; mission-scoped when mission_id is set.

    Invariant: caps are non-negative; revocation happens exactly once and is
    never undone (resumption issues a new grant).
    """

    id: GrantId
    agent_id: AgentId
    mission_id: MissionId | None
    max_per_task: Money
    granted_by: str
    max_total: Money | None = None
    revoked_at: datetime | None = None

    def __post_init__(self) -> None:
        if self.max_per_task.is_negative:
            raise InvalidGrantError("per-task cap must be non-negative")
        if self.max_total is not None and self.max_total.is_negative:
            raise InvalidGrantError("total cap must be non-negative")
        if not self.granted_by:
            raise InvalidGrantError("grants record who approved them")

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, SpendGrant):
            return NotImplemented
        return self.id == other.id

    def __hash__(self) -> int:
        return hash(self.id)

    @property
    def is_active(self) -> bool:
        return self.revoked_at is None

    @property
    def is_mission_scoped(self) -> bool:
        return self.mission_id is not None

    def revoke(self, revoked_at: datetime) -> None:
        """Revoke exactly once (a security block revokes the mission-scoped grant)."""
        if self.revoked_at is not None:
            raise AlreadyRevokedError(f"grant {self.id} is already revoked")
        self.revoked_at = revoked_at


def effective_grant(
    mission_grant: SpendGrant | None, org_grant: SpendGrant | None
) -> SpendGrant | None:
    """An active mission-scoped grant wins; otherwise the active org-level grant."""
    if mission_grant is not None and not mission_grant.is_mission_scoped:
        raise InvalidGrantError("the mission grant argument must be mission-scoped")
    if org_grant is not None and org_grant.is_mission_scoped:
        raise InvalidGrantError("the org grant argument must be org-level")
    if mission_grant is not None and mission_grant.is_active:
        return mission_grant
    if org_grant is not None and org_grant.is_active:
        return org_grant
    return None
