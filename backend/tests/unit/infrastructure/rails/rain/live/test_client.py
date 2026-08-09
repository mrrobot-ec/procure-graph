"""The Api-Key client owns authentication, decoding, and error translation."""

import httpx
import pytest

from procuregraph.infrastructure.rails.rain.live.client import RainApiClient
from procuregraph.infrastructure.rails.rain.live.config import RainLiveConfig
from procuregraph.infrastructure.rails.rain.live.errors import (
    RainApiError,
    RainProtocolError,
    RainTransportError,
)


def config() -> RainLiveConfig:
    return RainLiveConfig(
        api_base_url="https://rain.test",
        api_key="key-1",
        user_id="user-1",
        company_id="company-1",
        product_id="product-1",
        product_ref="",
        webhook_secret="secret",  # noqa: S106  # test-only HMAC input
    )


async def test_request_authenticates_decodes_and_handles_empty_successes() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/json":
            return httpx.Response(200, json={"ok": True})
        if request.url.path == "/empty":
            return httpx.Response(204)
        return httpx.Response(200, content=b"")

    client = RainApiClient(config(), httpx.MockTransport(handler))
    assert await client.request("POST", "/json", query={"limit": 1}, payload={"x": 1}) == {
        "ok": True
    }
    assert await client.request("GET", "/empty") is None
    assert await client.request("GET", "/contentless") is None
    await client.aclose()

    assert requests[0].headers["Api-Key"] == "key-1"
    assert requests[0].url.query == b"limit=1"


@pytest.mark.parametrize(
    ("response", "error", "message"),
    [
        (
            httpx.Response(
                401,
                json={"error": "Unauthorized", "message": "Invalid api key"},
            ),
            "Unauthorized",
            "Invalid api key",
        ),
        (httpx.Response(503, text="down"), "Service Unavailable", "down"),
    ],
)
async def test_error_responses_become_typed_api_errors(
    response: httpx.Response, error: str, message: str
) -> None:
    client = RainApiClient(config(), httpx.MockTransport(lambda _request: response))

    with pytest.raises(RainApiError) as raised:
        await client.request("GET", "/failure")
    await client.aclose()

    assert raised.value.error == error
    assert raised.value.message == message
    assert raised.value.raw_body == response.text


async def test_invalid_success_json_is_a_protocol_error() -> None:
    response = httpx.Response(200, content=b"not-json")
    client = RainApiClient(config(), httpx.MockTransport(lambda _request: response))

    with pytest.raises(RainProtocolError, match="valid JSON"):
        await client.request("GET", "/bad-json")
    await client.aclose()


async def test_httpx_failure_is_an_ambiguous_transport_error() -> None:
    def fail(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline", request=request)

    client = RainApiClient(config(), httpx.MockTransport(fail))

    with pytest.raises(RainTransportError, match="ConnectError"):
        await client.request("GET", "/offline")
    await client.aclose()
