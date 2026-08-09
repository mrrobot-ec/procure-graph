from typing import Protocol

from procuregraph.domain.mandate.mandate import Mandate
from procuregraph.domain.shared.ids import MissionId


class MandatesRepository(Protocol):
    async def add(self, mandate: Mandate) -> None: ...

    async def get(self, mission_id: MissionId) -> Mandate | None: ...

    async def get_for_update(self, mission_id: MissionId) -> Mandate: ...
