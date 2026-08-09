"""HTTP adapter for a card-backed provider checkout and its response body."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final, cast

import httpx

from procuregraph.application.ports.provider_checkout import (
    ProviderCheckoutRequest,
    ProviderCheckoutResult,
)
from procuregraph.application.ports.x402_payment import PaymentFailure

_CLIENT_ERROR: Final = 400
_SERVER_ERROR: Final = 500
_REQUEST_TIMEOUT: Final = 408
_TOO_EARLY: Final = 425
_TOO_MANY_REQUESTS: Final = 429


class HttpProviderCheckout:
    """POST a scoped card once and retain the untrusted JSON response for parsing."""

    def __init__(self, http: httpx.AsyncClient) -> None:
        self._http = http

    async def checkout(
        self, request: ProviderCheckoutRequest
    ) -> ProviderCheckoutResult | PaymentFailure:
        try:
            response = await self._http.post(
                request.endpoint_url,
                json={"card_id": request.credential_ref},
                headers={"Idempotency-Key": request.idempotency_key},
            )
        except httpx.HTTPError as error:
            return PaymentFailure(
                stage="authorize",
                reason=type(error).__name__,
                retryable=True,
                payment_consumed=True,
            )
        body = _response_object(response)
        if response.status_code >= _CLIENT_ERROR:
            decline = _terminal_decline(response.status_code, body)
            if decline is not None:
                return PaymentFailure("authorize", decline, False, False)
            return PaymentFailure(
                "authorize",
                f"http_{response.status_code}",
                response.status_code >= _SERVER_ERROR
                or response.status_code in {_REQUEST_TIMEOUT, _TOO_EARLY, _TOO_MANY_REQUESTS},
                True,
            )
        if body is None:
            return PaymentFailure("authorize", "invalid_checkout_response", False, True)
        external_ref = body.get("transaction_id")
        if not isinstance(external_ref, str):
            return PaymentFailure("authorize", "missing_transaction_id", False, True)
        return ProviderCheckoutResult(external_ref, body)


def _response_object(response: httpx.Response) -> Mapping[str, object] | None:
    try:
        body = response.json()
    except ValueError:
        return None
    return cast("Mapping[str, object]", body) if isinstance(body, dict) else None


def _terminal_decline(status_code: int, body: Mapping[str, object] | None) -> str | None:
    """Accept only the provider contract's explicit terminal-decline shape."""
    if status_code != httpx.codes.PAYMENT_REQUIRED or body is None:
        return None
    reason = body.get("declined_reason")
    if body.get("status") != "declined" or not isinstance(reason, str) or not reason:
        return None
    return reason
