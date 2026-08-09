"""Small Api-Key HTTP client with an injectable httpx transport."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, cast

import httpx

from procuregraph.infrastructure.rails.rain.live.config import RainLiveConfig
from procuregraph.infrastructure.rails.rain.live.errors import (
    RainApiError,
    RainProtocolError,
    RainTransportError,
)

_NO_CONTENT: Final = 204


@dataclass(frozen=True, slots=True)
class RainApiResponse:
    """Decoded response plus the exact JSON bytes rendered as text for evidence."""

    body: object
    raw_body: str


class RainApiClient:
    """Own Rain authentication, HTTP lifetime, and error-envelope translation."""

    def __init__(
        self,
        config: RainLiveConfig,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=config.api_base_url,
            headers={"Api-Key": config.api_key, "Accept": "application/json"},
            timeout=config.http_timeout_seconds,
            transport=transport,
        )

    async def request(
        self,
        method: str,
        path: str,
        *,
        query: dict[str, str | int] | None = None,
        payload: dict[str, object] | None = None,
        headers: dict[str, str] | None = None,
    ) -> object:
        """Return decoded JSON, translating httpx and Rain failures at the boundary."""
        response = await self.request_with_raw(
            method,
            path,
            query=query,
            payload=payload,
            headers=headers,
        )
        return response.body

    async def request_with_raw(
        self,
        method: str,
        path: str,
        *,
        query: dict[str, str | int] | None = None,
        payload: dict[str, object] | None = None,
        headers: dict[str, str] | None = None,
    ) -> RainApiResponse:
        """Return decoded JSON together with its verbatim response text."""
        try:
            response = await self._http.request(
                method, path, params=query, json=payload, headers=headers
            )
        except httpx.HTTPError as error:
            raise RainTransportError(type(error).__name__) from error
        if response.is_error:
            raise _api_error(response)
        if response.status_code == _NO_CONTENT or not response.content:
            return RainApiResponse(None, "")
        try:
            body = cast(object, response.json())
        except ValueError as error:
            raise RainProtocolError("Rain success response is not valid JSON") from error
        return RainApiResponse(body, response.text)

    async def aclose(self) -> None:
        """Close the owned HTTP connection pool."""
        await self._http.aclose()


def _api_error(response: httpx.Response) -> RainApiError:
    try:
        payload = cast(object, response.json())
    except ValueError:
        payload = None
    if isinstance(payload, dict):
        error = str(payload.get("error", response.reason_phrase))
        message = str(payload.get("message", response.text))
    else:
        error = response.reason_phrase
        message = response.text
    return RainApiError(response.status_code, error, message, response.text)


__all__ = ["RainApiClient", "RainApiResponse"]
