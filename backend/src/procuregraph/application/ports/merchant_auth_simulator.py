"""MerchantAuthSimulatorPort: demo merchant mock ONLY — never implemented by a real adapter."""

from __future__ import annotations

from typing import Protocol

from procuregraph.application.ports.card_authorization import (
    CardAuthorizationResult as AuthorizationResult,
)
from procuregraph.domain.shared.money import Money


class MerchantAuthSimulatorPort(Protocol):
    """Simulates the demo merchant charging an issued card (design/01 §7, review B23)."""

    async def simulate_authorization(
        self, card_ref: str, merchant_id: str, amount: Money
    ) -> AuthorizationResult:
        """Attempt an authorization against the mock issuer's decision order."""
        ...


__all__ = ["AuthorizationResult", "MerchantAuthSimulatorPort"]
