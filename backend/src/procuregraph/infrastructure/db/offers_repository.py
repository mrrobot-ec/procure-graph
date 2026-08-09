"""Intent-oriented SQL repository for provider offers and selection."""

from __future__ import annotations

from collections.abc import Mapping
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from procuregraph.application.ports.records import ProviderOffer
from procuregraph.domain.evidence.hashing import JsonValue
from procuregraph.domain.shared.ids import MissionId, OfferId
from procuregraph.infrastructure.db import offer_converter
from procuregraph.infrastructure.db.tables import provider_offers, providers, selection_decisions

_OFFER_QUERY = select(
    provider_offers,
    providers.c.category,
    providers.c.rail.label("provider_rail"),
    providers.c.endpoint_url,
    providers.c.trial_endpoint_url,
).join(providers, providers.c.id == provider_offers.c.provider_id)


class SqlOffersRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, offer: ProviderOffer) -> None:
        # Provider rows are immutable catalog seed data. Discovery may add only
        # the mission-scoped offer; a missing provider fails at the foreign key.
        _, offer_row = offer_converter.from_domain(offer)
        await self._session.execute(provider_offers.insert().values(**offer_row))

    async def get(self, offer_id: OfferId) -> ProviderOffer:
        row = (
            (await self._session.execute(_OFFER_QUERY.where(provider_offers.c.id == offer_id)))
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise KeyError(offer_id)
        return offer_converter.to_domain(row)

    async def for_mission(self, mission_id: MissionId) -> tuple[ProviderOffer, ...]:
        rows = (
            (
                await self._session.execute(
                    _OFFER_QUERY.where(provider_offers.c.mission_id == mission_id).order_by(
                        provider_offers.c.id
                    )
                )
            )
            .mappings()
            .all()
        )
        return tuple(offer_converter.to_domain(row) for row in rows)

    async def mark_selected(
        self,
        mission_id: MissionId,
        offer_id: OfferId,
        *,
        scoring_policy_version: str = "repository-selection",
        scoring_policy_hash: str = "repository-selection",
        term_breakdown: Mapping[str, JsonValue] | None = None,
    ) -> None:
        await self._session.execute(
            selection_decisions.insert().values(
                id=uuid4(),
                mission_id=mission_id,
                offer_id=offer_id,
                scoring_policy_version=scoring_policy_version,
                scoring_policy_hash=scoring_policy_hash,
                term_breakdown=dict(term_breakdown or {}),
            )
        )

    async def selected_for_mission(self, mission_id: MissionId) -> ProviderOffer | None:
        offer_id = (
            await self._session.execute(
                select(selection_decisions.c.offer_id).where(
                    selection_decisions.c.mission_id == mission_id
                )
            )
        ).scalar_one_or_none()
        return await self.get(OfferId(offer_id)) if offer_id is not None else None


__all__ = ["SqlOffersRepository"]
