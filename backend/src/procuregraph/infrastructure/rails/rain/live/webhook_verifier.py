"""Configurable live Rain webhook verifier with unresolved defaults isolated."""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Callable, Mapping
from datetime import UTC, datetime

from procuregraph.application.ports.errors import InvalidWebhookError
from procuregraph.application.ports.rain_webhook_verifier import WebhookEvent
from procuregraph.infrastructure.rails.rain.errors import (
    WebhookSignatureError,
    WebhookTimestampError,
)
from procuregraph.infrastructure.rails.rain.live.config import RainLiveConfig
from procuregraph.infrastructure.rails.rain.live.errors import RainLiveError
from procuregraph.infrastructure.rails.rain.live.mapper import LiveRainMapper


class LiveRainWebhookVerifier:
    """Authenticate live deliveries before allowing JSON into the application."""

    def __init__(
        self,
        config: RainLiveConfig,
        mapper: LiveRainMapper,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self._config = config
        self._mapper = mapper
        self._now = now or _utc_now

    async def verify(self, headers: Mapping[str, str], body: bytes) -> WebhookEvent:
        """Verify timestamp and signature, then map the authenticated envelope."""
        try:
            return self._verify(headers, body)
        except (WebhookSignatureError, WebhookTimestampError, RainLiveError) as error:
            raise InvalidWebhookError(f"Rain webhook verification failed: {error}") from error

    def _verify(self, headers: Mapping[str, str], body: bytes) -> WebhookEvent:
        normalized = {key.lower(): value for key, value in headers.items()}
        timestamp = normalized.get(self._config.webhook_timestamp_header.lower())
        if timestamp is None:
            raise WebhookTimestampError("missing Rain webhook timestamp")
        timestamp_seconds = _timestamp_seconds(timestamp)
        now_seconds = int(self._now().timestamp())
        if abs(now_seconds - timestamp_seconds) > self._config.webhook_tolerance_seconds:
            raise WebhookTimestampError("Rain webhook timestamp is outside the replay window")
        supplied = normalized.get(self._config.webhook_signature_header.lower())
        expected = self._signature(timestamp, body)
        if supplied is None or not hmac.compare_digest(_signature_value(supplied), expected):
            raise WebhookSignatureError("invalid Rain webhook signature")
        return self._mapper.webhook_event(body, hashlib.sha256(body).hexdigest())

    def _signature(self, timestamp: str, body: bytes) -> str:
        if not self._config.webhook_secret:
            raise WebhookSignatureError("Rain webhook secret is not configured")
        # TODO(rain-conformance): signature input, header names, prefix and algorithm are
        # inferred in research/01 §5. Change this verifier/config only after readiness
        # webhook probes establish Rain's official delivery contract.
        digest = hashlib.sha256
        if self._config.webhook_algorithm == "hmac-sha512":
            digest = hashlib.sha512
        signed = timestamp.encode() + b"." + body
        return hmac.new(self._config.webhook_secret.encode(), signed, digest).hexdigest()


def _timestamp_seconds(value: str) -> int:
    try:
        return int(value)
    except ValueError as error:
        raise WebhookTimestampError("invalid Rain webhook timestamp") from error


def _signature_value(value: str) -> str:
    """Accept a raw hex digest or the common algorithm=hex presentation."""
    return value.rsplit("=", maxsplit=1)[-1].strip()


def _utc_now() -> datetime:
    return datetime.now(UTC)


__all__ = ["LiveRainWebhookVerifier"]
