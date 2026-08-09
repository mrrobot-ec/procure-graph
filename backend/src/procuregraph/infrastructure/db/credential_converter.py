"""Anti-corruption conversion for scoped credentials."""

from __future__ import annotations

from datetime import datetime, timedelta
from math import ceil
from typing import cast
from uuid import UUID

from procuregraph.domain.payment.card_scope import CardScope
from procuregraph.domain.payment.credential import Credential, CredentialState
from procuregraph.domain.shared.ids import CredentialId, PaymentId
from procuregraph.domain.shared.money import Money
from procuregraph.infrastructure.db.row_types import PersistenceRow


def from_domain(credential: Credential, now: datetime) -> dict[str, object]:
    return {
        "id": credential.id,
        "proposal_id": credential.proposal_id,
        "merchant_lock": credential.scope.merchant_lock,
        "limit_minor": credential.scope.limit.amount_minor,
        "expires_at": now + timedelta(minutes=credential.scope.expires_after_minutes),
        "state": credential.state.value,
    }


def to_domain(row: PersistenceRow, now: datetime) -> Credential:
    expires_at = cast(datetime, row["expires_at"])
    minutes = max(1, ceil((expires_at - now).total_seconds() / 60))
    return Credential(
        id=CredentialId(cast(UUID, row["id"])),
        proposal_id=PaymentId(cast(UUID, row["proposal_id"])),
        scope=CardScope(
            merchant_lock=cast(str, row["merchant_lock"]),
            limit=Money(cast(int, row["limit_minor"]), "USD"),
            expires_after_minutes=minutes,
        ),
        state=CredentialState(cast(str, row["state"])),
    )


__all__ = ["from_domain", "to_domain"]
