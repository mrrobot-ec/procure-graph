"""HTTP client stub for the backend's mock-Rain merchant-authorization endpoint.

LegacyBatch's checkout charges its flat price against the buyer's Rain scoped
card by asking the backend's MockRainCardIssuer to simulate a merchant
authorization. Contract (normative: docs/research/01 §5): the backend applies
the first-hit decision order — card_inactive, card_expired,
single_use_exhausted, merchant_not_allowed, mcc_not_allowed, over_limit —
and returns the simulated transaction JSON (camelCase vendor shape). The
endpoint URL comes from MOCK_RAIN_URL; the request body is the port signature
in snake_case: {card_id, merchant_id, merchant_name, mcc, amount_cents}.
"""

from __future__ import annotations

from dataclasses import dataclass

import httpx


@dataclass(frozen=True)
class MerchantIdentity:
    """The merchant fields a simulated authorization is scored against."""

    merchant_id: str
    merchant_name: str
    mcc: str


@dataclass(frozen=True)
class AuthorizationOutcome:
    """Vendor-neutral result of a simulated card authorization (states lowercase)."""

    approved: bool
    status: str
    declined_reason: str | None
    transaction_id: str | None


class MerchantAuthSimulatorClient:
    """Calls POST {MOCK_RAIN_URL} and maps the vendor transaction to a neutral outcome."""

    def __init__(self, authorize_url: str, http: httpx.AsyncClient) -> None:
        self._authorize_url = authorize_url
        self._http = http

    async def authorize(
        self, card_id: str, merchant: MerchantIdentity, amount_cents: int
    ) -> AuthorizationOutcome:
        """Simulate one authorization; approval means any non-declined status."""
        response = await self._http.post(
            self._authorize_url,
            json={
                "card_id": card_id,
                "merchant_id": merchant.merchant_id,
                "merchant_name": merchant.merchant_name,
                "mcc": merchant.mcc,
                "amount_cents": amount_cents,
            },
        )
        response.raise_for_status()
        transaction = response.json()
        status = str(transaction["status"]).lower()
        declined_reason = transaction.get("declinedReason")
        transaction_id = transaction.get("id")
        return AuthorizationOutcome(
            approved=status != "declined",
            status=status,
            declined_reason=str(declined_reason) if declined_reason is not None else None,
            transaction_id=str(transaction_id) if transaction_id is not None else None,
        )
