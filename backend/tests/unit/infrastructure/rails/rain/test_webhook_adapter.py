"""RainWebhookVerifierAdapter maps the authenticated event into the application DTO."""

import pytest

from procuregraph.application.ports.errors import InvalidWebhookError
from procuregraph.infrastructure.rails.rain.ids import SeededIdGenerator
from procuregraph.infrastructure.rails.rain.webhook import MockRainWebhook, WebhookKind
from procuregraph.infrastructure.rails.rain.webhook_adapter import (
    RainWebhookVerifierAdapter,
)

from .conftest import SECRET, FakeClock


async def test_verifier_binding_retains_kind_hash_and_raw_body() -> None:
    webhook = MockRainWebhook(SECRET, FakeClock(), SeededIdGenerator("mission"))
    adapter = RainWebhookVerifierAdapter(webhook)
    delivery = webhook.emit(WebhookKind.TRANSACTION_CREATED, {"id": "tx-1"})

    event = await adapter.verify(delivery.headers, delivery.body)

    assert event.event_id.startswith("wh-")
    assert event.kind == "transaction/created"
    assert len(event.payload_hash) == 64
    assert event.payload == {"raw_body": delivery.body.decode()}


async def test_verifier_binding_propagates_typed_invalid_delivery() -> None:
    webhook = MockRainWebhook(SECRET, FakeClock(), SeededIdGenerator("mission"))
    adapter = RainWebhookVerifierAdapter(webhook)
    with pytest.raises(InvalidWebhookError):
        await adapter.verify({}, b"invalid")
