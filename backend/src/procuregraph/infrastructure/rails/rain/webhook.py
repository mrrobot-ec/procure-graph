"""Mock-only Rain webhook signing and verification; not a sandbox claim."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import cast

from procuregraph.domain.shared.clock import Clock
from procuregraph.domain.shared.id_generator import IdGenerator
from procuregraph.infrastructure.rails.rain.errors import (
    WebhookPayloadError,
    WebhookSignatureError,
    WebhookTimestampError,
)

SIGNATURE_HEADER = "X-Rain-Signature"
TIMESTAMP_HEADER = "X-Rain-Timestamp"
MAX_TIMESTAMP_SKEW_SECONDS = 300
WEBHOOK_SECRET_ENV = "MOCK_RAIN_WEBHOOK_SECRET"  # noqa: S105  # env key, not a secret


class WebhookKind(StrEnum):
    """The four mock event emissions required by the Rain research contract."""

    CARD_CREATED = "card/created"
    CARD_UPDATED = "card/updated"
    TRANSACTION_CREATED = "transaction/created"
    TRANSACTION_UPDATED = "transaction/updated"


@dataclass(frozen=True, slots=True)
class SignedWebhook:
    """A raw deterministic delivery ready for an HTTP sender or unit test."""

    headers: Mapping[str, str]
    body: bytes


@dataclass(frozen=True, slots=True)
class VerifiedWebhook:
    """Authenticated event identity, kind, hash, and parsed payload."""

    event_id: str
    kind: str
    payload_hash: str
    payload: Mapping[str, object]
    raw_body: bytes


class MockRainWebhook:
    """Sign and verify the mock-only HMAC-SHA256 scheme from research/01 §5."""

    def __init__(self, secret: str, clock: Clock, ids: IdGenerator) -> None:
        if not secret:
            raise ValueError(f"{WEBHOOK_SECRET_ENV} is required")
        self._secret = secret.encode()
        self._clock = clock
        self._ids = ids

    @classmethod
    def from_env(
        cls,
        clock: Clock,
        ids: IdGenerator,
        environ: Mapping[str, str] | None = None,
    ) -> MockRainWebhook:
        """Read the mock-only HMAC secret once at the process boundary."""
        source = os.environ if environ is None else environ
        return cls(source.get(WEBHOOK_SECRET_ENV, ""), clock, ids)

    def emit(self, kind: WebhookKind, resource: Mapping[str, object]) -> SignedWebhook:
        """Build and sign one canonical mock delivery."""
        sent_at = self._clock.now()
        resource_type, resource_action = kind.value.split("/", maxsplit=1)
        body = json.dumps(
            {
                "id": f"wh-{self._ids.new_id()}",
                "resourceType": resource_type,
                "resourceAction": resource_action,
                "sentAt": _wire_datetime(sent_at),
                "resource": dict(resource),
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
        timestamp = str(int(sent_at.timestamp()))
        signature = self._signature(timestamp, body)
        return SignedWebhook(
            headers={SIGNATURE_HEADER: signature, TIMESTAMP_HEADER: timestamp}, body=body
        )

    def verify(self, headers: Mapping[str, str], raw_body: bytes) -> VerifiedWebhook:
        """Authenticate signature/window, then parse the mock event envelope."""
        normalized = {key.lower(): value for key, value in headers.items()}
        timestamp = normalized.get(TIMESTAMP_HEADER.lower())
        if timestamp is None:
            raise WebhookTimestampError("missing Rain webhook timestamp")
        try:
            timestamp_seconds = int(timestamp)
        except ValueError as error:
            raise WebhookTimestampError("invalid Rain webhook timestamp") from error
        now_seconds = int(self._clock.now().timestamp())
        if abs(now_seconds - timestamp_seconds) > MAX_TIMESTAMP_SKEW_SECONDS:
            raise WebhookTimestampError("Rain webhook timestamp is outside the 5-minute window")
        supplied = normalized.get(SIGNATURE_HEADER.lower())
        if supplied is None or not hmac.compare_digest(
            supplied, self._signature(timestamp, raw_body)
        ):
            raise WebhookSignatureError("invalid Rain webhook signature")
        payload = _event_payload(raw_body)
        return VerifiedWebhook(
            event_id=cast(str, payload["id"]),
            kind=f"{payload['resourceType']}/{payload['resourceAction']}",
            payload_hash=hashlib.sha256(raw_body).hexdigest(),
            payload=payload,
            raw_body=raw_body,
        )

    def _signature(self, timestamp: str, raw_body: bytes) -> str:
        signed = timestamp.encode() + b"." + raw_body
        return hmac.new(self._secret, signed, hashlib.sha256).hexdigest()


def _event_payload(raw_body: bytes) -> dict[str, object]:
    try:
        decoded = cast(object, json.loads(raw_body))
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise WebhookPayloadError("Rain webhook body is not valid JSON") from error
    if not isinstance(decoded, dict):
        raise WebhookPayloadError("Rain webhook body must be an object")
    if not all(isinstance(decoded.get(field), str) for field in _STRING_FIELDS):
        raise WebhookPayloadError("Rain webhook envelope fields are invalid")
    if not isinstance(decoded.get("resource"), dict):
        raise WebhookPayloadError("Rain webhook resource must be an object")
    return {str(key): value for key, value in decoded.items()}


_STRING_FIELDS = ("id", "resourceType", "resourceAction", "sentAt")


def _wire_datetime(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")
