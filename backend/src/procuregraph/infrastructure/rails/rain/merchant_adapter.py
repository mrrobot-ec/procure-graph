"""Mock-only MerchantAuthSimulatorPort binding, separate from issuer swapping."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from procuregraph.application.ports.card_authorization import (
    CardAuthorizationRequest as ApplicationAuthorizationRequest,
)
from procuregraph.application.ports.merchant_auth_simulator import AuthorizationResult
from procuregraph.domain.shared.money import Money
from procuregraph.infrastructure.rails.rain.decision import AuthorizationRequest
from procuregraph.infrastructure.rails.rain.mock_issuer import MockRainCardIssuer
from procuregraph.infrastructure.rails.rain.store import AuthorizationState


@dataclass(frozen=True, slots=True)
class MerchantProfile:
    """Merchant metadata absent from the narrow application authorization port."""

    name: str
    mcc: str


class MockMerchantAuthAdapter:
    """Resolve merchant metadata and invoke the richer mock decision engine."""

    def __init__(
        self, issuer: MockRainCardIssuer, merchants: Mapping[str, MerchantProfile]
    ) -> None:
        self._issuer = issuer
        self._merchants = dict(merchants)

    async def simulate_authorization(
        self, card_ref: str, merchant_id: str, amount: Money
    ) -> AuthorizationResult:
        """Satisfy MerchantAuthSimulatorPort without adding methods to real adapters."""
        if amount.currency != "USD":
            raise ValueError("Rain mock authorizations require USD")
        try:
            merchant = self._merchants[merchant_id]
        except KeyError as error:
            raise ValueError(f"unknown mock merchant: {merchant_id}") from error
        transaction = await self._issuer.simulate_authorization(
            AuthorizationRequest(
                card_ref,
                merchant_id,
                merchant.name,
                merchant.mcc,
                amount.amount_minor,
            )
        )
        return AuthorizationResult(
            approved=transaction.state is not AuthorizationState.REJECTED,
            auth_id=transaction.id,
            declined_reason=transaction.declined_reason,
        )

    async def authorize(self, request: ApplicationAuthorizationRequest) -> AuthorizationResult:
        """Also satisfy the real checkout consumer port while remaining mock-only."""
        return await self.simulate_authorization(
            request.card_ref, request.merchant_id, request.amount
        )
