from typing import Protocol

from procuregraph.application.ports.auditions import AuditionEvidence
from procuregraph.domain.shared.ids import MissionId


class AuditionsRepository(Protocol):
    async def add(self, evidence: AuditionEvidence) -> None: ...

    async def for_mission(self, mission_id: MissionId) -> tuple[AuditionEvidence, ...]: ...
