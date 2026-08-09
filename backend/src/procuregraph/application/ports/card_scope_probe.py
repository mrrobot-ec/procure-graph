"""Optional demo proof that an active card rejects a mismatched merchant."""

from __future__ import annotations

from typing import Protocol

from procuregraph.application.ports.card_authorization import CardAuthorizationResult
from procuregraph.domain.shared.money import Money


class CardScopeProbePort(Protocol):
    """Record one wrong-merchant authorization attempt before legitimate checkout."""

    async def probe_scope(self, card_ref: str, amount: Money) -> CardAuthorizationResult | None:
        """Return the real probe outcome, or None when no proof was requested."""
        ...
