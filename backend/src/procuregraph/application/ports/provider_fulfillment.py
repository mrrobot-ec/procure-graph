"""Post-settlement provider fulfillment without initiating another payment."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class ProviderFulfillmentRequest:
    endpoint_url: str
    transaction_id: str
    idempotency_key: str


class ProviderFulfillmentPort(Protocol):
    """Fetch the purchased provider result after the rail proves settlement."""

    async def fulfill(self, request: ProviderFulfillmentRequest) -> Mapping[str, object]: ...
