"""RainWebhookVerifierPort: the webhook receiver's authentication need."""

from procuregraph.application.ports.rain_webhook_verifier import (
    RainWebhookVerifierPort,
    WebhookEvent,
)
from tests.unit.application.fakes import FakeRainWebhookVerifier


async def test_the_fake_satisfies_the_protocol() -> None:
    event = WebhookEvent(
        event_id="evt-1",
        kind="transaction.settled",
        payload_hash="sha256:abc",
        payload={"auth_id": "auth-1"},
    )
    verifier: RainWebhookVerifierPort = FakeRainWebhookVerifier(event)
    verified = await verifier.verify({"x-signature": "sig"}, b"{}")
    assert verified == event
