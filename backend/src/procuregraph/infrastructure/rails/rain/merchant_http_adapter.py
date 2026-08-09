"""Mock-only detailed HTTP authorization binding used by LegacyBatch."""

from __future__ import annotations

from collections.abc import Mapping

from procuregraph.infrastructure.rails.rain.decision import AuthorizationRequest
from procuregraph.infrastructure.rails.rain.mapper import RainMapper
from procuregraph.infrastructure.rails.rain.mock_issuer import MockRainCardIssuer
from procuregraph.infrastructure.rails.rain.store import AuthorizationState


class MockMerchantHttpAdapter:
    """Validate the detailed merchant payload and return the mapped transaction."""

    def __init__(self, issuer: MockRainCardIssuer) -> None:
        self._issuer = issuer
        self._mapper = RainMapper()

    async def simulate_authorization(self, request: Mapping[str, object]) -> Mapping[str, object]:
        """Expose all five research fields without widening the application port."""
        authorization = AuthorizationRequest(
            card_id=_required_string(request, "card_id"),
            merchant_id=_required_string(request, "merchant_id"),
            merchant_name=_required_string(request, "merchant_name"),
            mcc=_required_string(request, "mcc"),
            amount_cents=_required_integer(request, "amount_cents"),
        )
        transaction = await self._issuer.simulate_authorization(authorization)
        if transaction.state is AuthorizationState.AUTHORIZED:
            transaction = await self._issuer.complete_transaction(transaction.id)
        return self._mapper.transaction(transaction)


def _required_string(request: Mapping[str, object], field: str) -> str:
    value = request.get(field)
    if not isinstance(value, str) or not value:
        raise ValueError(f"{field} must be a non-empty string")
    return value


def _required_integer(request: Mapping[str, object], field: str) -> int:
    value = request.get(field)
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"{field} must be an integer")
    return value
