"""Anti-corruption conversion for payment proposals."""

from __future__ import annotations

from typing import cast
from uuid import UUID

from procuregraph.domain.payment.proposal import PaymentProposal
from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.payment.states import ProposalState
from procuregraph.domain.shared.ids import MissionId, OfferId, PaymentId, PoolId, ProviderId, TaskId
from procuregraph.domain.shared.money import Money
from procuregraph.infrastructure.db.row_types import PersistenceRow


def from_domain(proposal: PaymentProposal) -> dict[str, object]:
    return {
        "id": proposal.id,
        "mission_id": proposal.mission_id,
        "pool_id": proposal.pool_id,
        "task_id": proposal.task_id,
        "provider_id": proposal.provider_id,
        "offer_id": proposal.offer_id,
        "rail": proposal.rail.value,
        "amount_minor": proposal.amount.amount_minor,
        "currency": proposal.amount.currency,
        "state": proposal.state.value,
        "version": proposal.version,
    }


def to_domain(row: PersistenceRow) -> PaymentProposal:
    offer = cast(UUID | None, row["offer_id"])
    task = cast(UUID | None, row["task_id"])
    return PaymentProposal(
        id=PaymentId(cast(UUID, row["id"])),
        mission_id=MissionId(cast(UUID, row["mission_id"])),
        pool_id=PoolId(cast(UUID, row["pool_id"])),
        task_id=TaskId(task) if task is not None else None,
        provider_id=ProviderId(cast(str, row["provider_id"])),
        rail=Rail(cast(str, row["rail"])),
        amount=Money(cast(int, row["amount_minor"]), cast(str, row["currency"])),
        offer_id=OfferId(offer) if offer is not None else None,
        state=ProposalState(cast(str, row["state"])),
        version=cast(int, row["version"]),
    )


__all__ = ["from_domain", "to_domain"]
