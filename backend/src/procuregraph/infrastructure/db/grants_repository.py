"""Intent-oriented SQL repository for grants and consumable reservations."""

from __future__ import annotations

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from procuregraph.domain.agents.grant import SpendGrant
from procuregraph.domain.agents.grant_reservation import GrantReservation
from procuregraph.domain.shared.ids import AgentId, GrantId, MissionId, PaymentId
from procuregraph.domain.shared.money import Money
from procuregraph.infrastructure.db import grant_converter
from procuregraph.infrastructure.db.tables import grant_reservations, spend_grants


class SqlGrantsRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._grants: dict[GrantId, SpendGrant] = {}
        self._reservations: dict[PaymentId, GrantReservation] = {}

    async def add(self, grant: SpendGrant) -> None:
        await self._session.execute(
            spend_grants.insert().values(**grant_converter.from_domain(grant))
        )

    async def mission_grant_for_update(
        self, agent_id: AgentId, mission_id: MissionId
    ) -> SpendGrant | None:
        return await self._locked(agent_id, mission_id)

    async def org_grant_for_update(self, agent_id: AgentId) -> SpendGrant | None:
        return await self._locked(agent_id, None)

    async def add_reservation(self, reservation: GrantReservation) -> None:
        await self._session.execute(
            grant_reservations.insert().values(
                **grant_converter.reservation_from_domain(reservation)
            )
        )

    async def reservation_for_proposal(self, proposal_id: PaymentId) -> GrantReservation | None:
        row = (
            (
                await self._session.execute(
                    select(grant_reservations)
                    .where(grant_reservations.c.proposal_id == proposal_id)
                    .with_for_update()
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            return None
        reservation = grant_converter.reservation_to_domain(row)
        self._reservations[proposal_id] = reservation
        return reservation

    async def reserved_total(self, grant_id: GrantId) -> Money:
        total = (
            await self._session.execute(
                select(func.coalesce(func.sum(grant_reservations.c.amount_minor), 0)).where(
                    grant_reservations.c.grant_id == grant_id,
                    grant_reservations.c.status.in_(("reserved", "committed")),
                )
            )
        ).scalar_one()
        return Money(int(total), "USD")

    async def flush(self) -> None:
        for grant in self._grants.values():
            await self._session.execute(
                update(spend_grants)
                .where(spend_grants.c.id == grant.id)
                .values(revoked_at=grant.revoked_at)
            )
        for reservation in self._reservations.values():
            await self._session.execute(
                update(grant_reservations)
                .where(grant_reservations.c.id == reservation.id)
                .values(status=reservation.status.value)
            )

    async def _locked(self, agent_id: AgentId, mission_id: MissionId | None) -> SpendGrant | None:
        mission_clause = (
            spend_grants.c.mission_id.is_(None)
            if mission_id is None
            else spend_grants.c.mission_id == mission_id
        )
        row = (
            (
                await self._session.execute(
                    select(spend_grants)
                    .where(
                        spend_grants.c.agent_id == agent_id,
                        mission_clause,
                        spend_grants.c.revoked_at.is_(None),
                    )
                    .with_for_update()
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            return None
        grant = grant_converter.to_domain(row)
        self._grants[grant.id] = grant
        return grant


__all__ = ["SqlGrantsRepository"]
