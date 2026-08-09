"""Reconcile prepared x402 operations into settled, failed, or unknown state."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from x402.schemas import VerifyResponse

from procuregraph.infrastructure.rails.x402.payload import PreparedPayload, PreparedPayloadStore
from procuregraph.infrastructure.rails.x402.receipt import ReceiptVerifier, explorer_url


class SettlementState(StrEnum):
    """Deterministic rail states returned to reconciliation."""

    SETTLED = "settled"
    FAILED = "failed"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class SettlementResult:
    """The best available settlement evidence for one operation claim."""

    state: SettlementState
    tx_hash: str | None
    amount_minor: int | None
    explorer_url: str | None


class _FacilitatorVerifier(Protocol):
    async def verify(self, prepared: PreparedPayload) -> VerifyResponse | None: ...


class X402StatusEngine:
    """Combines persisted payload, facilitator verification, and RPC receipt state."""

    def __init__(
        self,
        store: PreparedPayloadStore,
        receipts: ReceiptVerifier,
        facilitator: _FacilitatorVerifier,
    ) -> None:
        self._store = store
        self._receipts = receipts
        self._facilitator = facilitator

    async def query(self, idempotency_key: str) -> SettlementResult:
        """Return unknown on outages; only return failed when failure is proven."""
        prepared = await self._store.load(idempotency_key)
        if prepared is None:
            return SettlementResult(SettlementState.UNKNOWN, None, None, None)
        if prepared.settlement_tx_hash is not None:
            return await self._from_receipt(prepared, prepared.settlement_tx_hash)
        verification = await self._facilitator.verify(prepared)
        if verification is None:
            return _without_transaction(prepared, SettlementState.UNKNOWN)
        transaction = _verification_transaction(verification)
        if transaction is not None:
            return await self._from_receipt(prepared, transaction)
        if not verification.is_valid and verification.invalid_reason != "nonce_already_used":
            return _without_transaction(prepared, SettlementState.FAILED)
        return _without_transaction(prepared, SettlementState.UNKNOWN)

    async def _from_receipt(self, prepared: PreparedPayload, tx_hash: str) -> SettlementResult:
        receipt_state = await self._receipts.transaction_state(tx_hash)
        state = SettlementState(receipt_state.value)
        return SettlementResult(state, tx_hash, prepared.amount_minor, explorer_url(tx_hash))


def _verification_transaction(response: VerifyResponse) -> str | None:
    if response.extra is None:
        return None
    transaction = response.extra.get("transaction")
    return transaction if isinstance(transaction, str) else None


def _without_transaction(prepared: PreparedPayload, state: SettlementState) -> SettlementResult:
    return SettlementResult(state, None, prepared.amount_minor, None)
