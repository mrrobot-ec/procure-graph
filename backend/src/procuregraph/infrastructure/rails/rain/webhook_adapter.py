"""RainWebhookVerifierPort binding for the mock-only HMAC codec."""

from __future__ import annotations

from collections.abc import Mapping

from procuregraph.application.ports.errors import InvalidWebhookError
from procuregraph.application.ports.rain_webhook_verifier import WebhookEvent
from procuregraph.infrastructure.rails.rain.errors import WebhookVerificationError
from procuregraph.infrastructure.rails.rain.webhook import MockRainWebhook


class RainWebhookVerifierAdapter:
    """Translate an authenticated mock envelope into the application event DTO."""

    def __init__(self, webhook: MockRainWebhook) -> None:
        self._webhook = webhook

    async def verify(self, headers: Mapping[str, str], body: bytes) -> WebhookEvent:
        """Verify the mock signature/window and retain its byte-stable raw payload."""
        try:
            verified = self._webhook.verify(headers, body)
        except WebhookVerificationError as error:
            raise InvalidWebhookError("Rain webhook verification failed") from error
        return WebhookEvent(
            event_id=verified.event_id,
            kind=verified.kind,
            payload_hash=verified.payload_hash,
            payload={"raw_body": verified.raw_body.decode()},
        )
