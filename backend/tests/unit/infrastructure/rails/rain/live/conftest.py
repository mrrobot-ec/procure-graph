"""Parameterized mock/live-with-stub inputs for the shared Rain port contract."""

import hashlib
import hmac
import json
from datetime import UTC, datetime
from typing import ClassVar

import httpx
import pytest

from procuregraph.application.ports.card_issuance import IssueCardRequest
from procuregraph.domain.payment.card_scope import CardScope
from procuregraph.domain.shared.money import Money
from procuregraph.infrastructure.rails.rain.card_adapter import RainCardAdapter
from procuregraph.infrastructure.rails.rain.ids import SeededIdGenerator
from procuregraph.infrastructure.rails.rain.live.factory import build_live_rain
from procuregraph.infrastructure.rails.rain.mock_issuer import MockRainCardIssuer
from procuregraph.infrastructure.rails.rain.store import MockRainStore
from procuregraph.infrastructure.rails.rain.webhook import MockRainWebhook, WebhookKind
from procuregraph.infrastructure.rails.rain.webhook_adapter import RainWebhookVerifierAdapter
from tests.unit.infrastructure.rails.rain.rain_port_contract import RainPortContractBundle

NOW = datetime(2026, 8, 8, 17, 21, 3, tzinfo=UTC)
SECRET = "live-rain-contract-secret"  # noqa: S105  # test-only HMAC input


class ContractClock:
    def now(self) -> datetime:
        return NOW


class LiveSettings:
    mock_rain_enabled = False
    environ: ClassVar[dict[str, str]] = {
        "RAIN_API_BASE_URL": "https://rain.test/v1/issuing",
        "RAIN_API_KEY": "rain-test-key",
        "RAIN_USER_ID": "user-1",
        "RAIN_COMPANY_ID": "company-1",
        "RAIN_PRODUCT_ID": "product-1",
        "RAIN_PRODUCT_REF": "product-ref-1",
        "RAIN_WEBHOOK_SECRET": SECRET,
        "RAIN_WEBHOOK_TOLERANCE_SECONDS": "9999999",
    }


class StatefulRainStub:
    def __init__(self) -> None:
        self.cards_by_key: dict[str, dict[str, object]] = {}
        self.card_statuses: dict[str, str] = {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["Api-Key"] == "rain-test-key"
        if request.method == "POST" and request.url.path.endswith("/users/user-1/cards"):
            key = request.headers["Idempotency-Key"]
            payload = json.loads(request.content)
            card = self.cards_by_key.setdefault(
                key,
                {
                    "id": f"card-{len(self.cards_by_key) + 1}",
                    "configuration": payload["configuration"],
                },
            )
            self.card_statuses[str(card["id"])] = "active"
            return httpx.Response(200, json=card)
        if request.method == "GET" and request.url.path.endswith("/cards"):
            return httpx.Response(200, json=list(self.cards_by_key.values()))
        if request.method == "PATCH" and "/cards/" in request.url.path:
            payload = json.loads(request.content)
            card_id = request.url.path.rsplit("/", maxsplit=1)[-1]
            self.card_statuses[card_id] = payload["status"]
            return httpx.Response(200, json={"id": card_id, "status": payload["status"]})
        if request.method == "GET" and request.url.path.endswith("/transactions"):
            return httpx.Response(200, json=[])
        raise AssertionError(f"unexpected Rain stub request: {request.method} {request.url}")


@pytest.fixture
def card_request() -> IssueCardRequest:
    return IssueCardRequest(
        scope=CardScope("mock-legacybatch", Money(1_200, "USD"), 20),
        display_name="operation-1",
        idempotency_key="issue-1",
    )


@pytest.fixture(params=("mock", "live"))
async def rain_ports(request: pytest.FixtureRequest) -> RainPortContractBundle:
    body = _webhook_body()
    if request.param == "mock":
        clock = ContractClock()
        webhook = MockRainWebhook(SECRET, clock, SeededIdGenerator("port-contract-webhook"))
        issuer = MockRainCardIssuer(
            MockRainStore(), webhook, SeededIdGenerator("port-contract-issuer"), clock
        )
        adapter = RainCardAdapter(issuer, clock)
        delivery = webhook.emit(WebhookKind.TRANSACTION_CREATED, {"id": "tx-1"})
        yield RainPortContractBundle(
            adapter,
            adapter,
            adapter,
            RainWebhookVerifierAdapter(webhook),
            dict(delivery.headers),
            delivery.body,
        )
        return
    stub = StatefulRainStub()
    ports = build_live_rain(LiveSettings(), transport=httpx.MockTransport(stub))
    timestamp = str(int(NOW.timestamp()))
    signature = hmac.new(
        SECRET.encode(), timestamp.encode() + b"." + body, hashlib.sha256
    ).hexdigest()
    yield RainPortContractBundle(
        ports.card_issuance,
        ports.card_lifecycle,
        ports.card_transactions,
        ports.webhook_verifier,
        {"X-Rain-Timestamp": timestamp, "X-Rain-Signature": signature},
        body,
    )
    await ports.aclose()


def _webhook_body() -> bytes:
    return json.dumps(
        {
            "id": "wh-1",
            "resourceType": "transaction",
            "resourceAction": "created",
            "sentAt": NOW.isoformat(),
            "resource": {"id": "tx-1", "cardId": "card-1", "status": "pending"},
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
