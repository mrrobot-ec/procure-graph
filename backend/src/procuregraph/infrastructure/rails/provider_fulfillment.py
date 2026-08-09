"""HTTP adapter for a payment-free, transaction-bound provider fulfillment."""

from __future__ import annotations

from collections.abc import Mapping
from typing import cast

import httpx

from procuregraph.application.ports.provider_fulfillment import ProviderFulfillmentRequest


class HttpProviderFulfillment:
    """Retrieve provider output only after a separate rail settlement is proven."""

    def __init__(self, http: httpx.AsyncClient) -> None:
        self._http = http

    async def fulfill(self, request: ProviderFulfillmentRequest) -> Mapping[str, object]:
        endpoint = _fulfillment_endpoint(request.endpoint_url)
        try:
            response = await self._http.post(
                endpoint,
                json={"transaction_id": request.transaction_id},
                headers={"Idempotency-Key": request.idempotency_key},
            )
            response.raise_for_status()
        except httpx.HTTPError as error:
            raise RuntimeError("provider fulfillment failed after settlement") from error
        try:
            body = response.json()
        except ValueError as error:
            raise RuntimeError("provider fulfillment response is not JSON") from error
        if not isinstance(body, dict):
            raise RuntimeError("provider fulfillment response must be an object")
        return cast("Mapping[str, object]", body)


def _fulfillment_endpoint(checkout_endpoint: str) -> str:
    suffix = "/checkout"
    if not checkout_endpoint.endswith(suffix):
        raise RuntimeError("provider checkout endpoint cannot derive fulfillment route")
    return f"{checkout_endpoint[: -len(suffix)]}/fulfill"


__all__ = ["HttpProviderFulfillment"]
