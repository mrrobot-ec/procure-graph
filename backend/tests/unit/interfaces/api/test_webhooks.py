"""Rain receiver dedup/security behavior and mock-route environment guard."""

import hashlib
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from procuregraph.application.ports.errors import InvalidWebhookError
from procuregraph.application.ports.rain_webhook_verifier import WebhookEvent
from procuregraph.application.ports.webhook_inbox import InboxClaim, InboxDisposition
from procuregraph.infrastructure.rails.rain.ids import SeededIdGenerator
from procuregraph.infrastructure.rails.rain.webhook import MockRainWebhook, WebhookKind
from procuregraph.infrastructure.rails.rain.webhook_adapter import (
    RainWebhookVerifierAdapter,
)
from procuregraph.interfaces.api.webhooks import include_rain_routes


class FakeVerifier:
    async def verify(self, headers: Mapping[str, str], body: bytes) -> WebhookEvent:
        if headers.get("X-Test-Signature") != "valid":
            raise InvalidWebhookError("invalid")
        return WebhookEvent(
            event_id=headers.get("X-Event-Id", "event-1"),
            kind="transaction/created",
            payload_hash=hashlib.sha256(body).hexdigest(),
            payload={"raw": body.decode()},
        )


class FakeInbox:
    def __init__(self) -> None:
        self.claims: dict[str, tuple[str, str]] = {}
        self.security_events: list[tuple[str, str, str]] = []

    def seed_uncheckpointed(self, event_id: str, payload_hash: str) -> None:
        self.claims[event_id] = (payload_hash, "received")

    async def claim(self, event: WebhookEvent) -> InboxClaim:
        event_id = event.event_id
        payload_hash = event.payload_hash
        record = self.claims.get(event_id)
        existing = record[0] if record is not None else None
        if existing is None:
            self.claims[event_id] = (payload_hash, "processed")
            return InboxClaim(InboxDisposition.ACCEPTED)
        if existing == payload_hash and record is not None and record[1] == "received":
            self.claims[event_id] = (payload_hash, "processed")
            return InboxClaim(InboxDisposition.REPROCESS, existing)
        if existing == payload_hash:
            return InboxClaim(InboxDisposition.DUPLICATE, existing)
        return InboxClaim(InboxDisposition.HASH_MISMATCH, existing)

    async def record_security_event(
        self, event_id: str, existing_hash: str, received_hash: str
    ) -> None:
        self.security_events.append((event_id, existing_hash, received_hash))


class FakeAuthorizer:
    def __init__(self) -> None:
        self.requests: list[Mapping[str, object]] = []

    async def simulate_authorization(self, request: Mapping[str, object]) -> Mapping[str, object]:
        self.requests.append(request)
        return {"id": "tx-1", "status": "pending", "declinedReason": None}


class MutableClock:
    def __init__(self) -> None:
        self.current = datetime(2026, 8, 8, 17, 21, 3, tzinfo=UTC)

    def now(self) -> datetime:
        return self.current


async def client_for(
    monkeypatch: pytest.MonkeyPatch, *, mock_enabled: bool, authorizer=None
) -> tuple[AsyncClient, FakeInbox]:
    if mock_enabled:
        monkeypatch.setenv("MOCK_RAIN_ENABLED", "1")
    else:
        monkeypatch.delenv("MOCK_RAIN_ENABLED", raising=False)
    inbox = FakeInbox()
    application = FastAPI()
    include_rain_routes(application, FakeVerifier(), inbox, authorizer)
    return (
        AsyncClient(transport=ASGITransport(app=application), base_url="http://testserver"),
        inbox,
    )


async def test_webhook_accepts_then_deduplicates_sent_before_checkpoint_replay(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, inbox = await client_for(monkeypatch, mock_enabled=False)
    async with client:
        first = await client.post(
            "/webhooks/rain", content=b'{"same":true}', headers={"X-Test-Signature": "valid"}
        )
        replay = await client.post(
            "/webhooks/rain", content=b'{"same":true}', headers={"X-Test-Signature": "valid"}
        )

    assert first.status_code == 202
    assert replay.status_code == 200
    assert replay.json() == {"status": "duplicate"}
    assert len(inbox.claims) == 1


async def test_received_but_uncheckpointed_event_is_reprocessed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, inbox = await client_for(monkeypatch, mock_enabled=False)
    body = b'{"retry":true}'
    inbox.seed_uncheckpointed("event-retry", hashlib.sha256(body).hexdigest())
    async with client:
        response = await client.post(
            "/webhooks/rain",
            content=body,
            headers={"X-Test-Signature": "valid", "X-Event-Id": "event-retry"},
        )

    assert response.status_code == 202
    assert response.json() == {"status": "reprocessed"}


async def test_duplicate_id_hash_mismatch_is_409_and_security_event(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, inbox = await client_for(monkeypatch, mock_enabled=False)
    headers = {"X-Test-Signature": "valid", "X-Event-Id": "event-security"}
    async with client:
        await client.post("/webhooks/rain", content=b"first", headers=headers)
        mismatch = await client.post("/webhooks/rain", content=b"changed", headers=headers)

    first_hash = hashlib.sha256(b"first").hexdigest()
    changed_hash = hashlib.sha256(b"changed").hexdigest()
    assert mismatch.status_code == 409
    assert inbox.security_events == [("event-security", first_hash, changed_hash)]


async def test_invalid_webhook_is_401_without_an_inbox_claim(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, inbox = await client_for(monkeypatch, mock_enabled=False)
    async with client:
        response = await client.post("/webhooks/rain", content=b"untrusted")

    assert response.status_code == 401
    assert inbox.claims == {}


async def test_receiver_exercises_real_signature_and_expiry_verifier(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("MOCK_RAIN_ENABLED", raising=False)
    clock = MutableClock()
    webhook = MockRainWebhook("receiver-test-key", clock, SeededIdGenerator("mission"))
    delivery = webhook.emit(WebhookKind.TRANSACTION_CREATED, {"id": "tx-1"})
    inbox = FakeInbox()
    application = FastAPI()
    include_rain_routes(application, RainWebhookVerifierAdapter(webhook), inbox)

    async with AsyncClient(
        transport=ASGITransport(app=application), base_url="http://testserver"
    ) as client:
        valid = await client.post("/webhooks/rain", content=delivery.body, headers=delivery.headers)
        invalid = await client.post(
            "/webhooks/rain",
            content=delivery.body,
            headers={**delivery.headers, "X-Rain-Signature": "bad"},
        )
        clock.current += timedelta(seconds=301)
        expired = await client.post(
            "/webhooks/rain", content=delivery.body, headers=delivery.headers
        )

    assert valid.status_code == 202
    assert invalid.status_code == 401
    assert expired.status_code == 401


async def test_mock_authorization_route_is_absent_without_explicit_env_opt_in(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _ = await client_for(monkeypatch, mock_enabled=False, authorizer=FakeAuthorizer())
    async with client:
        response = await client.post("/mock-rain/authorize", json={})
    assert response.status_code == 404


async def test_mock_authorization_route_forwards_exact_legacybatch_fields(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    authorizer = FakeAuthorizer()
    client, _ = await client_for(monkeypatch, mock_enabled=True, authorizer=authorizer)
    body = {
        "card_id": "card-1",
        "merchant_id": "mock-legacybatch",
        "merchant_name": "LegacyBatch Inc",
        "mcc": "5734",
        "amount_cents": 1_200,
    }
    async with client:
        response = await client.post("/mock-rain/authorize", json=body)

    assert response.status_code == 200
    assert response.json()["id"] == "tx-1"
    assert authorizer.requests == [body]


def test_enabled_mock_route_requires_an_authorizer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MOCK_RAIN_ENABLED", "1")
    with pytest.raises(RuntimeError, match="mock authorization adapter"):
        include_rain_routes(FastAPI(), FakeVerifier(), FakeInbox())
