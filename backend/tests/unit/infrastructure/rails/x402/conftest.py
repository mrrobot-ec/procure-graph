from __future__ import annotations

import base64
import json
from collections.abc import Mapping
from dataclasses import replace
from uuid import UUID

import pytest
from x402.http.utils import encode_payment_required_header, encode_payment_response_header
from x402.schemas import PaymentRequired, PaymentRequirements, ResourceInfo, SettleResponse

from procuregraph.infrastructure.rails.x402.payload import PreparedPayload

PAYMENT_ID = "pay_12345678-1234-5678-1234-567812345678"
TX_HASH = "0x" + "ab" * 32
BUYER = "0x1111111111111111111111111111111111111111"
SELLER = "0x2222222222222222222222222222222222222222"
ASSET = "0x534b2f3A21130d7a60830c2Df862319e593943A3"


def challenge_header(*, network: str = "eip155:10143", amount: str = "10000") -> str:
    requirement = PaymentRequirements(
        scheme="exact",
        network=network,
        amount=amount,
        asset=ASSET,
        pay_to=SELLER,
        max_timeout_seconds=60,
        extra={"name": "USDC", "version": "2"},
    )
    required = PaymentRequired(
        x402_version=2,
        resource=ResourceInfo(url="https://provider.test/benchmark"),
        accepts=[requirement],
        extensions={
            "payment-identifier": {
                "info": {"required": True},
                "schema": {"type": "object"},
            }
        },
    )
    return encode_payment_required_header(required)


def malformed_offer_header() -> str:
    payload = {
        "x402Version": 2,
        "resource": {"url": "https://provider.test/benchmark"},
        "accepts": [
            {
                "scheme": "exact",
                "amount": "10000",
                "asset": ASSET,
                "payTo": SELLER,
                "maxTimeoutSeconds": 60,
                "extra": {"name": "USDC", "version": "2"},
            }
        ],
        "extensions": {},
    }
    return base64.b64encode(json.dumps(payload).encode()).decode()


def settlement_header(*, success: bool = True, tx_hash: str = TX_HASH) -> str:
    response = SettleResponse(
        success=success,
        transaction=tx_hash,
        network="eip155:10143",
        payer=BUYER,
        amount="10000",
        error_reason=None if success else "insufficient_funds",
    )
    return encode_payment_response_header(response)


class StubIdGenerator:
    def new_id(self) -> UUID:
        return UUID("12345678-1234-5678-1234-567812345678")


class RecordingSigner:
    def __init__(self) -> None:
        self.calls = 0

    def sign(self, challenge, payment_id: str) -> bytes:
        self.calls += 1
        accepted = challenge.offer.model_dump(by_alias=True)
        payload = {
            "x402Version": 2,
            "resource": challenge.required.resource.model_dump(by_alias=True),
            "accepted": accepted,
            "payload": {
                "signature": "0xsigned",
                "authorization": {
                    "from": BUYER,
                    "to": SELLER,
                    "value": "10000",
                    "validAfter": "0",
                    "validBefore": "9999999999",
                    "nonce": "0x" + "01" * 32,
                },
            },
            "extensions": {"payment-identifier": {"info": {"required": True, "id": payment_id}}},
        }
        return base64.b64encode(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode())


class MemoryStore:
    def __init__(self) -> None:
        self.values: dict[str, PreparedPayload] = {}
        self.events: list[str] = []

    async def load(self, idempotency_key: str) -> PreparedPayload | None:
        return self.values.get(idempotency_key)

    async def persist_first(
        self, idempotency_key: str, prepared: PreparedPayload
    ) -> PreparedPayload:
        self.events.append("persist")
        return self.values.setdefault(idempotency_key, prepared)

    async def record_settlement(self, idempotency_key: str, tx_hash: str) -> None:
        self.values[idempotency_key] = replace(
            self.values[idempotency_key], settlement_tx_hash=tx_hash
        )


@pytest.fixture
def store() -> MemoryStore:
    return MemoryStore()


@pytest.fixture
def signer() -> RecordingSigner:
    return RecordingSigner()


@pytest.fixture
def request_body() -> Mapping[str, str]:
    return {"fixture": "audition-a"}
