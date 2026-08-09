from __future__ import annotations

import json
from dataclasses import replace

import httpx
import pytest
from conftest import TX_HASH, MemoryStore
from test_client import prepared_payload
from x402.schemas import VerifyResponse

from procuregraph.infrastructure.rails.x402.receipt import (
    ReceiptState,
    ReceiptVerifier,
    explorer_url,
)
from procuregraph.infrastructure.rails.x402.status import (
    SettlementState,
    X402StatusEngine,
)


class StubFacilitator:
    def __init__(self, response: VerifyResponse | None) -> None:
        self.response = response

    async def verify(self, _prepared):
        return self.response


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("rpc_result", "expected"),
    [
        ({"status": "0x1"}, ReceiptState.SETTLED),
        ({"status": "0x0"}, ReceiptState.FAILED),
        (None, ReceiptState.UNKNOWN),
        ({"status": "unexpected"}, ReceiptState.UNKNOWN),
    ],
)
async def test_receipt_lookup_states(respx_mock, rpc_result, expected: ReceiptState) -> None:
    route = respx_mock.post("https://rpc.test").mock(
        return_value=httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": rpc_result})
    )
    async with httpx.AsyncClient() as http:
        state = await ReceiptVerifier(http, "https://rpc.test").transaction_state(TX_HASH)

    assert state is expected
    request_body = json.loads(route.calls[0].request.content)
    assert request_body["method"] == "eth_getTransactionReceipt"
    assert request_body["params"] == [TX_HASH]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "response",
    [
        httpx.ReadTimeout("slow"),
        httpx.Response(503),
        httpx.Response(200, content=b"bad"),
        httpx.Response(200, json=[]),
    ],
)
async def test_receipt_transport_protocol_errors_are_unknown(respx_mock, response) -> None:
    route = respx_mock.post("https://rpc.test")
    if isinstance(response, Exception):
        route.mock(side_effect=response)
    else:
        route.mock(return_value=response)
    async with httpx.AsyncClient() as http:
        assert (
            await ReceiptVerifier(http, "https://rpc.test").transaction_state(TX_HASH)
            is ReceiptState.UNKNOWN
        )


def test_explorer_url_is_deterministic() -> None:
    assert explorer_url(TX_HASH) == f"https://testnet.monadexplorer.com/tx/{TX_HASH}"


@pytest.mark.asyncio
async def test_status_uses_receipt_for_recorded_transaction(respx_mock) -> None:
    store = MemoryStore()
    store.values["settled"] = replace(prepared_payload(), settlement_tx_hash=TX_HASH)
    respx_mock.post("https://rpc.test").mock(
        return_value=httpx.Response(200, json={"result": {"status": "0x1"}})
    )
    async with httpx.AsyncClient() as http:
        result = await X402StatusEngine(
            store,
            ReceiptVerifier(http, "https://rpc.test"),
            StubFacilitator(None),
        ).query("settled")

    assert result.state is SettlementState.SETTLED
    assert result.tx_hash == TX_HASH
    assert result.amount_minor == 1
    assert result.explorer_url == explorer_url(TX_HASH)


@pytest.mark.asyncio
async def test_status_missing_operation_is_unknown() -> None:
    store = MemoryStore()
    async with httpx.AsyncClient() as http:
        result = await X402StatusEngine(
            store,
            ReceiptVerifier(http, "https://rpc.test"),
            StubFacilitator(None),
        ).query("missing")

    assert result.state is SettlementState.UNKNOWN
    assert result.tx_hash is None
    assert result.amount_minor is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("verification", "expected"),
    [
        (None, SettlementState.UNKNOWN),
        (
            VerifyResponse(is_valid=True, payer="0x1"),
            SettlementState.UNKNOWN,
        ),
        (
            VerifyResponse(is_valid=False, invalid_reason="insufficient_funds", payer="0x1"),
            SettlementState.FAILED,
        ),
        (
            VerifyResponse(is_valid=False, invalid_reason="nonce_already_used", payer="0x1"),
            SettlementState.UNKNOWN,
        ),
    ],
)
async def test_status_uses_facilitator_when_no_transaction(
    verification: VerifyResponse | None, expected: SettlementState
) -> None:
    store = MemoryStore()
    store.values["pending"] = prepared_payload()
    async with httpx.AsyncClient() as http:
        result = await X402StatusEngine(
            store,
            ReceiptVerifier(http, "https://rpc.test"),
            StubFacilitator(verification),
        ).query("pending")

    assert result.state is expected
    assert result.amount_minor == 1


@pytest.mark.asyncio
async def test_status_follows_facilitator_transaction_to_receipt(respx_mock) -> None:
    store = MemoryStore()
    store.values["remote"] = prepared_payload()
    verification = VerifyResponse(
        is_valid=False,
        invalid_reason="nonce_already_used",
        payer="0x1",
        extra={"transaction": TX_HASH},
    )
    respx_mock.post("https://rpc.test").mock(
        return_value=httpx.Response(200, json={"result": {"status": "0x1"}})
    )
    async with httpx.AsyncClient() as http:
        result = await X402StatusEngine(
            store,
            ReceiptVerifier(http, "https://rpc.test"),
            StubFacilitator(verification),
        ).query("remote")

    assert result.state is SettlementState.SETTLED
    assert result.tx_hash == TX_HASH
