"""Anti-corruption conversion for spend grants and reservations."""

from __future__ import annotations

from datetime import datetime
from typing import cast
from uuid import UUID

from procuregraph.domain.agents.grant import SpendGrant
from procuregraph.domain.agents.grant_reservation import GrantReservation, ReservationStatus
from procuregraph.domain.shared.ids import AgentId, GrantId, MissionId, PaymentId
from procuregraph.domain.shared.money import Money
from procuregraph.infrastructure.db.row_types import PersistenceRow


def from_domain(grant: SpendGrant) -> dict[str, object]:
    return {
        "id": grant.id,
        "agent_id": grant.agent_id,
        "mission_id": grant.mission_id,
        "max_per_task_minor": grant.max_per_task.amount_minor,
        "max_total_minor": grant.max_total.amount_minor if grant.max_total is not None else None,
        "currency": grant.max_per_task.currency,
        "granted_by": grant.granted_by,
        "revoked_at": grant.revoked_at,
    }


def to_domain(row: PersistenceRow) -> SpendGrant:
    currency = cast(str, row["currency"])
    mission = cast(UUID | None, row["mission_id"])
    total = cast(int | None, row["max_total_minor"])
    return SpendGrant(
        id=GrantId(cast(UUID, row["id"])),
        agent_id=AgentId(cast(UUID, row["agent_id"])),
        mission_id=MissionId(mission) if mission is not None else None,
        max_per_task=Money(cast(int, row["max_per_task_minor"]), currency),
        max_total=Money(total, currency) if total is not None else None,
        granted_by=cast(str, row["granted_by"]),
        revoked_at=cast(datetime | None, row["revoked_at"]),
    )


def reservation_from_domain(reservation: GrantReservation) -> dict[str, object]:
    return {
        "id": reservation.id,
        "grant_id": reservation.grant_id,
        "proposal_id": reservation.proposal_id,
        "amount_minor": reservation.amount.amount_minor,
        "status": reservation.status.value,
    }


def reservation_to_domain(row: PersistenceRow) -> GrantReservation:
    return GrantReservation(
        id=cast(UUID, row["id"]),
        grant_id=GrantId(cast(UUID, row["grant_id"])),
        proposal_id=PaymentId(cast(UUID, row["proposal_id"])),
        amount=Money(cast(int, row["amount_minor"]), "USD"),
        status=ReservationStatus(cast(str, row["status"])),
    )


__all__ = [
    "from_domain",
    "reservation_from_domain",
    "reservation_to_domain",
    "to_domain",
]
