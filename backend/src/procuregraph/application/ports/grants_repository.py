from typing import Protocol

from procuregraph.domain.agents.grant import SpendGrant
from procuregraph.domain.agents.grant_reservation import GrantReservation
from procuregraph.domain.shared.ids import AgentId, GrantId, MissionId, PaymentId
from procuregraph.domain.shared.money import Money


class GrantsRepository(Protocol):
    async def add(self, grant: SpendGrant) -> None: ...

    async def mission_grant_for_update(
        self, agent_id: AgentId, mission_id: MissionId
    ) -> SpendGrant | None: ...

    async def org_grant_for_update(self, agent_id: AgentId) -> SpendGrant | None: ...

    async def add_reservation(self, reservation: GrantReservation) -> None: ...

    async def reservation_for_proposal(self, proposal_id: PaymentId) -> GrantReservation | None: ...

    async def reserved_total(self, grant_id: GrantId) -> Money: ...
