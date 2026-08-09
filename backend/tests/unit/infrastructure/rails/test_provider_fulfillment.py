"""Payment-free provider fulfillment is transaction-bound and fail-closed."""

import httpx
import pytest

from procuregraph.application.ports.provider_fulfillment import ProviderFulfillmentRequest
from procuregraph.infrastructure.rails.provider_fulfillment import HttpProviderFulfillment


def request(endpoint: str = "https://provider.test/checkout") -> ProviderFulfillmentRequest:
    return ProviderFulfillmentRequest(endpoint, "rain-tx-1", "attempt:1")


async def test_fulfillment_uses_the_settled_transaction_and_idempotency_key() -> None:
    seen: list[httpx.Request] = []

    def handler(outbound: httpx.Request) -> httpx.Response:
        seen.append(outbound)
        return httpx.Response(
            200,
            json={"transaction_id": "rain-tx-1", "notes": "untrusted provider text"},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await HttpProviderFulfillment(client).fulfill(request())

    assert result["notes"] == "untrusted provider text"
    assert seen[0].url.path == "/fulfill"
    assert seen[0].headers["idempotency-key"] == "attempt:1"
    assert seen[0].content == b'{"transaction_id":"rain-tx-1"}'


@pytest.mark.parametrize(
    ("endpoint", "response", "message"),
    [
        ("https://provider.test/order", None, "cannot derive"),
        (
            "https://provider.test/checkout",
            httpx.Response(503, json={"error": "down"}),
            "failed after settlement",
        ),
        (
            "https://provider.test/checkout",
            httpx.Response(200, content=b"not-json"),
            "not JSON",
        ),
        (
            "https://provider.test/checkout",
            httpx.Response(200, json=[]),
            "must be an object",
        ),
    ],
)
async def test_fulfillment_failures_never_create_a_fixture_artifact(
    endpoint: str,
    response: httpx.Response | None,
    message: str,
) -> None:
    def handler(_outbound: httpx.Request) -> httpx.Response:
        assert response is not None
        return response

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(RuntimeError, match=message):
            await HttpProviderFulfillment(client).fulfill(request(endpoint))
