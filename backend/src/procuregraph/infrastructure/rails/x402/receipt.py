"""Verify Monad transaction receipts through an injected JSON-RPC client."""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from typing import cast

import httpx

EXPLORER_BASE_URL = "https://testnet.monadexplorer.com/tx"


class ReceiptState(StrEnum):
    """The on-chain state visible in a transaction receipt."""

    SETTLED = "settled"
    FAILED = "failed"
    UNKNOWN = "unknown"


class ReceiptVerifier:
    """Maps eth_getTransactionReceipt to a typed settlement state."""

    def __init__(self, http: httpx.AsyncClient, rpc_url: str) -> None:
        self._http = http
        self._rpc_url = rpc_url

    async def transaction_state(self, tx_hash: str) -> ReceiptState:
        """Return unknown for transport, pending, or malformed receipt responses."""
        try:
            response = await self._http.post(
                self._rpc_url,
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "eth_getTransactionReceipt",
                    "params": [tx_hash],
                },
            )
            response.raise_for_status()
            decoded = cast(object, response.json())
        except (httpx.HTTPError, ValueError):
            return ReceiptState.UNKNOWN
        receipt = _receipt(decoded)
        if receipt is None:
            return ReceiptState.UNKNOWN
        if receipt.get("status") == "0x1":
            return ReceiptState.SETTLED
        if receipt.get("status") == "0x0":
            return ReceiptState.FAILED
        return ReceiptState.UNKNOWN


def explorer_url(tx_hash: str) -> str:
    """Build the authoritative Monad testnet explorer link."""
    return f"{EXPLORER_BASE_URL}/{tx_hash}"


def _receipt(decoded: object) -> Mapping[str, object] | None:
    if not isinstance(decoded, dict):
        return None
    result = decoded.get("result")
    return result if isinstance(result, dict) else None
