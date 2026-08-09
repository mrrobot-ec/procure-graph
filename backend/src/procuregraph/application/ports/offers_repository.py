from collections.abc import Mapping
from typing import Protocol

from procuregraph.application.ports.offers import ProviderOffer
from procuregraph.domain.evidence.hashing import JsonValue
from procuregraph.domain.shared.ids import MissionId, OfferId


class OffersRepository(Protocol):
    async def add(self, offer: ProviderOffer) -> None: ...

    async def get(self, offer_id: OfferId) -> ProviderOffer: ...

    async def for_mission(self, mission_id: MissionId) -> tuple[ProviderOffer, ...]: ...

    async def mark_selected(
        self,
        mission_id: MissionId,
        offer_id: OfferId,
        *,
        scoring_policy_version: str = "repository-selection",
        scoring_policy_hash: str = "repository-selection",
        term_breakdown: Mapping[str, JsonValue] | None = None,
    ) -> None: ...

    async def selected_for_mission(self, mission_id: MissionId) -> ProviderOffer | None: ...
