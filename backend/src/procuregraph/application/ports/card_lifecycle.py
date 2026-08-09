"""CardLifecyclePort: freeze/retire needs of the saga, compensation, and retirement."""

from __future__ import annotations

from typing import Protocol

from procuregraph.domain.payment.credential import CredentialState


class CardLifecyclePort(Protocol):
    """Freezes or retires an issued card; both operations require idempotency keys."""

    async def freeze_card(self, card_ref: str, idempotency_key: str) -> None:
        """Lock the card against further authorizations."""
        ...

    async def retire_card(self, card_ref: str, idempotency_key: str) -> None:
        """Permanently cancel the card (state=canceled at the issuer)."""
        ...

    async def card_state(self, card_ref: str) -> CredentialState:
        """Query the issuer before replaying a lifecycle mutation."""
        ...
