"""Live webhook verification is configurable and fails closed before parsing."""

import hashlib
import hmac
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from procuregraph.application.ports.errors import InvalidWebhookError
from procuregraph.infrastructure.rails.rain.live.config import RainLiveConfig
from procuregraph.infrastructure.rails.rain.live.mapper import LiveRainMapper
from procuregraph.infrastructure.rails.rain.live.webhook_verifier import (
    LiveRainWebhookVerifier,
)

NOW = datetime(2026, 8, 8, tzinfo=UTC)
SECRET = "webhook-test-input"  # noqa: S105  # test-only HMAC input
BODY = json.dumps(
    {
        "id": "wh-1",
        "resourceType": "card",
        "resourceAction": "updated",
        "resource": {"id": "card-1"},
    },
    separators=(",", ":"),
).encode()


def config(algorithm: str = "hmac-sha256") -> RainLiveConfig:
    return RainLiveConfig(
        api_base_url="https://rain.test",
        api_key="key",
        user_id="user",
        company_id="company",
        product_id="product",
        product_ref="",
        webhook_secret=SECRET,
        webhook_signature_header="X-Sig",
        webhook_timestamp_header="X-Time",
        webhook_algorithm=algorithm,
        webhook_tolerance_seconds=300,
    )


def signed_headers(algorithm: str = "hmac-sha256", *, prefix: bool = False) -> dict[str, str]:
    timestamp = str(int(NOW.timestamp()))
    digest = hashlib.sha512 if algorithm == "hmac-sha512" else hashlib.sha256
    signature = hmac.new(SECRET.encode(), timestamp.encode() + b"." + BODY, digest).hexdigest()
    return {"X-Time": timestamp, "X-Sig": f"sha={signature}" if prefix else signature}


@pytest.mark.parametrize("algorithm", ["hmac-sha256", "hmac-sha512"])
async def test_valid_raw_or_prefixed_signatures_are_accepted(algorithm: str) -> None:
    rain_config = config(algorithm)
    verifier = LiveRainWebhookVerifier(rain_config, LiveRainMapper(rain_config), lambda: NOW)

    event = await verifier.verify(signed_headers(algorithm, prefix=True), BODY)

    assert event.event_id == "wh-1"


@pytest.mark.parametrize(
    ("headers", "message"),
    [
        ({"X-Sig": "value"}, "missing"),
        ({"X-Time": "bad", "X-Sig": "value"}, "invalid"),
        (
            {"X-Time": str(int((NOW - timedelta(seconds=301)).timestamp())), "X-Sig": "value"},
            "outside",
        ),
        ({"X-Time": str(int(NOW.timestamp()))}, "signature"),
        (
            {"X-Time": str(int(NOW.timestamp())), "X-Sig": "wrong"},
            "signature",
        ),
    ],
)
async def test_invalid_timestamp_or_signature_is_rejected_before_parsing(
    headers: dict[str, str], message: str
) -> None:
    rain_config = config()
    verifier = LiveRainWebhookVerifier(rain_config, LiveRainMapper(rain_config), lambda: NOW)

    with pytest.raises(InvalidWebhookError, match=message):
        await verifier.verify(headers, b"not-json")


async def test_authenticated_invalid_payload_is_a_protocol_error() -> None:
    bad_body = b"not-json"
    timestamp = str(int(NOW.timestamp()))
    signature = hmac.new(
        SECRET.encode(), timestamp.encode() + b"." + bad_body, hashlib.sha256
    ).hexdigest()
    rain_config = config()
    verifier = LiveRainWebhookVerifier(rain_config, LiveRainMapper(rain_config), lambda: NOW)

    with pytest.raises(InvalidWebhookError, match="valid JSON"):
        await verifier.verify({"X-Time": timestamp, "X-Sig": signature}, bad_body)


async def test_missing_webhook_secret_fails_closed() -> None:
    rain_config = replace(config(), webhook_secret="")
    verifier = LiveRainWebhookVerifier(rain_config, LiveRainMapper(rain_config), lambda: NOW)

    with pytest.raises(InvalidWebhookError, match="not configured"):
        await verifier.verify(signed_headers(), BODY)
