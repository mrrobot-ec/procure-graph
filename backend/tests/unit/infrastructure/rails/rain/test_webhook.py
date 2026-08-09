"""Mock-only HMAC webhooks authenticate body bytes and a five-minute window."""

import hashlib
import hmac
import json
from datetime import timedelta

import pytest

from procuregraph.infrastructure.rails.rain.errors import (
    WebhookPayloadError,
    WebhookSignatureError,
    WebhookTimestampError,
)
from procuregraph.infrastructure.rails.rain.ids import SeededIdGenerator
from procuregraph.infrastructure.rails.rain.webhook import (
    SIGNATURE_HEADER,
    TIMESTAMP_HEADER,
    MockRainWebhook,
    WebhookKind,
)

from .conftest import NOW, SECRET, FakeClock


def test_valid_signature_round_trips_event_and_hash() -> None:
    webhook = MockRainWebhook(SECRET, FakeClock(), SeededIdGenerator("mission"))
    delivery = webhook.emit(WebhookKind.CARD_CREATED, {"id": "card-1"})

    verified = webhook.verify(delivery.headers, delivery.body)

    assert verified.event_id.startswith("wh-")
    assert verified.kind == "card/created"
    assert verified.payload_hash == hashlib.sha256(delivery.body).hexdigest()
    assert verified.payload["resource"] == {"id": "card-1"}
    assert verified.raw_body == delivery.body


def test_ids_are_deterministic_for_the_same_seed() -> None:
    first = MockRainWebhook(SECRET, FakeClock(), SeededIdGenerator("mission"))
    second = MockRainWebhook(SECRET, FakeClock(), SeededIdGenerator("mission"))

    assert (
        first.emit(WebhookKind.CARD_CREATED, {}).body
        == second.emit(WebhookKind.CARD_CREATED, {}).body
    )


def test_empty_secret_is_rejected() -> None:
    with pytest.raises(ValueError, match="MOCK_RAIN_WEBHOOK_SECRET"):
        MockRainWebhook("", FakeClock(), SeededIdGenerator("mission"))


def test_secret_is_loaded_from_explicit_environment_mapping() -> None:
    webhook = MockRainWebhook.from_env(
        FakeClock(),
        SeededIdGenerator("mission"),
        {"MOCK_RAIN_WEBHOOK_SECRET": SECRET},
    )
    delivery = webhook.emit(WebhookKind.CARD_CREATED, {})
    assert webhook.verify(delivery.headers, delivery.body).kind == "card/created"


def test_missing_environment_secret_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MOCK_RAIN_WEBHOOK_SECRET", raising=False)
    with pytest.raises(ValueError, match="MOCK_RAIN_WEBHOOK_SECRET"):
        MockRainWebhook.from_env(FakeClock(), SeededIdGenerator("mission"))


def test_missing_or_invalid_timestamp_is_rejected() -> None:
    webhook = MockRainWebhook(SECRET, FakeClock(), SeededIdGenerator("mission"))
    delivery = webhook.emit(WebhookKind.CARD_CREATED, {})

    with pytest.raises(WebhookTimestampError, match="missing"):
        webhook.verify({SIGNATURE_HEADER: delivery.headers[SIGNATURE_HEADER]}, delivery.body)
    with pytest.raises(WebhookTimestampError, match="invalid"):
        webhook.verify(
            {SIGNATURE_HEADER: delivery.headers[SIGNATURE_HEADER], TIMESTAMP_HEADER: "later"},
            delivery.body,
        )


@pytest.mark.parametrize("offset", [timedelta(seconds=-301), timedelta(seconds=301)])
def test_expired_or_future_timestamp_is_rejected(offset: timedelta) -> None:
    clock = FakeClock()
    webhook = MockRainWebhook(SECRET, clock, SeededIdGenerator("mission"))
    delivery = webhook.emit(WebhookKind.CARD_CREATED, {})
    clock.current = NOW - offset

    with pytest.raises(WebhookTimestampError, match="5-minute"):
        webhook.verify(delivery.headers, delivery.body)


def test_missing_and_invalid_signatures_are_rejected() -> None:
    webhook = MockRainWebhook(SECRET, FakeClock(), SeededIdGenerator("mission"))
    delivery = webhook.emit(WebhookKind.CARD_CREATED, {})
    timestamp = delivery.headers[TIMESTAMP_HEADER]

    with pytest.raises(WebhookSignatureError):
        webhook.verify({TIMESTAMP_HEADER: timestamp}, delivery.body)
    with pytest.raises(WebhookSignatureError):
        webhook.verify(
            {TIMESTAMP_HEADER.lower(): timestamp, SIGNATURE_HEADER.lower(): "bad"}, delivery.body
        )


@pytest.mark.parametrize(
    "body",
    [
        b"not-json",
        b"[]",
        b'{"id":7}',
        b'{"id":"1","resourceType":"card","resourceAction":"created","sentAt":"now","resource":7}',
    ],
)
def test_authenticated_invalid_payload_is_rejected(body: bytes) -> None:
    webhook = MockRainWebhook(SECRET, FakeClock(), SeededIdGenerator("mission"))
    timestamp = str(int(NOW.timestamp()))
    signature = hmac.new(
        SECRET.encode(), timestamp.encode() + b"." + body, hashlib.sha256
    ).hexdigest()

    with pytest.raises(WebhookPayloadError):
        webhook.verify(
            {SIGNATURE_HEADER: signature, TIMESTAMP_HEADER: timestamp},
            body,
        )


def test_emitted_body_is_canonical_json() -> None:
    webhook = MockRainWebhook(SECRET, FakeClock(), SeededIdGenerator("mission"))
    delivery = webhook.emit(WebhookKind.TRANSACTION_UPDATED, {"z": 1, "a": 2})

    assert json.dumps(
        json.loads(delivery.body), sort_keys=True, separators=(",", ":")
    ).encode() == (delivery.body)
