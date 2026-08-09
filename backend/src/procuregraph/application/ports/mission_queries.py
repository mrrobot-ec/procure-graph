"""MissionQueriesPort: API-facing mission read models, separate from aggregates."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from procuregraph.domain.mandate.status import MandateStatus
from procuregraph.domain.shared.ids import MissionId


@dataclass(frozen=True, slots=True)
class MissionReadModel:
    """The stable mission projection exposed through the REST boundary."""

    id: MissionId
    objective: str
    status: MandateStatus
    total_budget_minor: int
    minimum_quality_bp: int
    attack_simulation_enabled: bool = False


class MissionQueriesPort(Protocol):
    """Reads mission projections without widening the mandate repository."""

    async def get(self, mission_id: MissionId) -> MissionReadModel | None:
        """Return one mission projection, or None when it does not exist."""
        ...
