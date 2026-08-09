"""HTTP facilitator client and official-to-local availability ladder."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import cast

import httpx
from x402.http.utils import decode_payment_signature_header
from x402.schemas import (
    PaymentPayload,
    SettleRequest,
    SettleResponse,
    SupportedResponse,
    VerifyRequest,
    VerifyResponse,
)

from procuregraph.infrastructure.rails.x402.payload import (
    EXACT_SCHEME,
    MONAD_NETWORK,
    X402_VERSION,
    PreparedPayload,
)

OFFICIAL_FACILITATOR_URL = "https://x402-facilitator.molandak.org"
SELF_HOSTED_FACILITATOR_URL = "http://x402-facilitator:8080"
MOCK_FACILITATOR_URL = "http://x402-mock:8080"


class FacilitatorClient:
    """Calls one parameterized facilitator through an injected HTTP client."""

    def __init__(self, http: httpx.AsyncClient, url: str) -> None:
        self._http = http
        self._url = url.rstrip("/")

    @property
    def url(self) -> str:
        """Return the normalized facilitator base URL."""
        return self._url

    async def supported(self) -> SupportedResponse | None:
        """Return advertised schemes, or unavailable for transport/protocol errors."""
        try:
            response = await self._http.get(f"{self._url}/supported")
            response.raise_for_status()
            return SupportedResponse.model_validate(cast(object, response.json()))
        except (httpx.HTTPError, ValueError):
            return None

    async def verify(self, prepared: PreparedPayload) -> VerifyResponse | None:
        """Ask the facilitator to verify the persisted signed payload."""
        try:
            payload = _decode_payload(prepared)
            body = VerifyRequest(
                x402_version=2,
                payment_payload=payload,
                payment_requirements=payload.accepted,
            )
            response = await self._http.post(
                f"{self._url}/verify", json=body.model_dump(by_alias=True)
            )
            response.raise_for_status()
            return VerifyResponse.model_validate(cast(object, response.json()))
        except (httpx.HTTPError, ValueError, UnicodeError):
            return None

    async def settle(self, prepared: PreparedPayload) -> SettleResponse | None:
        """Ask the facilitator to settle the persisted signed payload."""
        try:
            payload = _decode_payload(prepared)
            body = SettleRequest(
                x402_version=2,
                payment_payload=payload,
                payment_requirements=payload.accepted,
            )
            response = await self._http.post(
                f"{self._url}/settle", json=body.model_dump(by_alias=True)
            )
            response.raise_for_status()
            return SettleResponse.model_validate(cast(object, response.json()))
        except (httpx.HTTPError, ValueError, UnicodeError):
            return None


def facilitator_urls_from_env(environment: Mapping[str, str]) -> tuple[str, ...]:
    """Resolve the official, self-hosted, then mock facilitator ladder."""
    candidates = (
        environment.get("X402_FACILITATOR_URL") or OFFICIAL_FACILITATOR_URL,
        environment.get("X402_SELF_HOSTED_FACILITATOR_URL") or SELF_HOSTED_FACILITATOR_URL,
        environment.get("X402_MOCK_FACILITATOR_URL") or MOCK_FACILITATOR_URL,
    )
    normalized = (candidate.rstrip("/") for candidate in candidates)
    return tuple(dict.fromkeys(normalized))


async def select_facilitator(
    http: httpx.AsyncClient, urls: Sequence[str]
) -> FacilitatorClient | None:
    """Select the first reachable rung advertising exact on Monad testnet."""
    for url in urls:
        client = FacilitatorClient(http, url)
        supported = await client.supported()
        if supported is not None and _supports_monad_exact(supported):
            return client
    return None


def _decode_payload(prepared: PreparedPayload) -> PaymentPayload:
    decoded = decode_payment_signature_header(prepared.signature_header.decode("ascii"))
    if not isinstance(decoded, PaymentPayload):
        raise ValueError("prepared payload must use x402 v2")
    return decoded


def _supports_monad_exact(supported: SupportedResponse) -> bool:
    return any(
        kind.x402_version == X402_VERSION
        and kind.scheme == EXACT_SCHEME
        and kind.network == MONAD_NETWORK
        for kind in supported.kinds
    )
