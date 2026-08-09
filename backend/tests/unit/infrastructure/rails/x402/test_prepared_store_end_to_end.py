"""Finding 37: the DB-backed store makes retry provably byte-identical.

The engine is driven twice over the SAME durable key with the real
`SqlPreparedPayloadStore` behind it (sealed rows, first-writer-wins). The
second run must re-send the FIRST signature bytes and must not sign again.
"""

from typing import Any, cast

import httpx
import pytest
from conftest import (  # type: ignore[import-not-found]  # rootdir-relative test package
    PAYMENT_ID,
    TX_HASH,
    StubIdGenerator,
    challenge_header,
    settlement_header,
)
from test_prepared_store import (  # type: ignore[import-not-found]  # same package
    SECRET,
    FakeSession,
)

from procuregraph.infrastructure.rails.x402.crypto import unseal
from procuregraph.infrastructure.rails.x402.payload import PaymentCall
from procuregraph.infrastructure.rails.x402.payment import (
    PAYMENT_REQUIRED,
    PAYMENT_RESPONSE,
    PAYMENT_SIGNATURE,
    X402PaymentEngine,
)
from procuregraph.infrastructure.rails.x402.prepared_store import SqlPreparedPayloadStore

KEY = "attempt:00000000-0000-0000-0000-0000000000ff"
CALL = PaymentCall(
    endpoint_url="https://provider.test/benchmark",
    max_amount_minor=1_800,
    currency="USD",
    body={"proposal_id": "p-1"},
)


class CountingSigner:
    """Wraps the real signer so re-signing is observable."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.signatures = 0

    def sign(self, *args: Any, **kwargs: Any) -> Any:
        self.signatures += 1
        return self._inner.sign(*args, **kwargs)


@pytest.fixture
def rows() -> dict[str, dict[str, object]]:
    return {KEY: {"prepared_payload": None, "status": "in_progress"}}


def transport(seen: list[httpx.Request]) -> httpx.MockTransport:
    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.headers.get(PAYMENT_SIGNATURE) is None:
            return httpx.Response(402, headers={PAYMENT_REQUIRED: challenge_header()})
        return httpx.Response(
            200,
            json={"quality_bp": 9_800, "latency_ms": 430},
            headers={PAYMENT_RESPONSE: settlement_header()},
        )

    return httpx.MockTransport(handle)


async def test_a_retry_resends_the_first_signature_bytes_verbatim(
    rows: dict[str, dict[str, object]], signer: Any
):
    seen: list[httpx.Request] = []
    counting = CountingSigner(signer)
    store = SqlPreparedPayloadStore(cast("Any", FakeSession(rows)), SECRET)
    async with httpx.AsyncClient(transport=transport(seen)) as http:
        engine = X402PaymentEngine(http, cast("Any", counting), store, StubIdGenerator())

        first = await engine.pay(CALL, KEY)
        second = await engine.pay(CALL, KEY)

    assert first.__class__ is second.__class__
    signatures = [
        request.headers[PAYMENT_SIGNATURE]
        for request in seen
        if request.headers.get(PAYMENT_SIGNATURE) is not None
    ]
    assert len(signatures) == 2
    assert signatures[0] == signatures[1], "the retry must reuse the persisted bytes"
    assert counting.signatures == 1, "the retry must never re-sign"

    sealed = cast("bytes", rows[KEY]["prepared_payload"])
    assert PAYMENT_ID.encode() in unseal(SECRET, sealed)
    assert rows[KEY]["status"] == "prepared"


async def test_settlement_evidence_lands_on_the_sealed_row(
    rows: dict[str, dict[str, object]], signer: Any
):
    seen: list[httpx.Request] = []
    store = SqlPreparedPayloadStore(cast("Any", FakeSession(rows)), SECRET)
    async with httpx.AsyncClient(transport=transport(seen)) as http:
        await X402PaymentEngine(http, signer, store, StubIdGenerator()).pay(CALL, KEY)

    stored = await store.load(KEY)
    assert stored is not None
    assert stored.settlement_tx_hash == TX_HASH
