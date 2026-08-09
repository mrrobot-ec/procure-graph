"""Resolve the ISSUER's card reference for a proposal.

The credential's own id is ours, not the issuer's: it never identifies a card
at the rail. The issuer reference lives on the durable `issue_card` rail
operation (`external_ref`), which is also what links the credential row to the
issuer (`credential_id`). Every outbound card call resolves through here.
"""

from __future__ import annotations

from typing import Protocol

from procuregraph.application.ports.rail_operations import RailOperationType
from procuregraph.application.ports.rail_operations_repository import RailOperationsRepository
from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.shared.ids import PaymentId


def issue_key(proposal_id: PaymentId) -> str:
    """The durable idempotency key for a proposal's single issuance."""
    return f"issue:{proposal_id}"


async def issuer_card_ref(
    uow: RailOperationReader, rail: Rail, proposal_id: PaymentId
) -> str | None:
    """Return the issuer's card reference, or None when no card was issued."""
    operation = await uow.rail_operations.by_key(
        rail, RailOperationType.ISSUE_CARD, issue_key(proposal_id)
    )
    return operation.external_ref if operation is not None else None


class RailOperationReader(Protocol):
    rail_operations: RailOperationsRepository
