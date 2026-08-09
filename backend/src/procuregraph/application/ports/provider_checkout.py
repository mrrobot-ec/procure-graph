"""Consumer-shaped port for a provider checkout that returns post-purchase data."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from procuregraph.application.ports.x402_payment import PaymentFailure


@dataclass(frozen=True)
class ProviderCheckoutRequest:
    """The credential and durable key for one already-authorized checkout attempt."""

    endpoint_url: str
    credential_ref: str
    idempotency_key: str


@dataclass(frozen=True)
class ProviderCheckoutResult:
    """A successful provider charge plus its untrusted response body."""

    external_ref: str
    response_body: Mapping[str, object]


class ProviderCheckoutPort(Protocol):
    """Execute one merchant-initiated checkout without interpreting its response."""

    async def checkout(
        self, request: ProviderCheckoutRequest
    ) -> ProviderCheckoutResult | PaymentFailure: ...
