#!/usr/bin/env python3
"""Run a non-CI $0.05 x402 settlement against the configured ExactFlow provider."""

from __future__ import annotations

import asyncio
import os
import sys
from dataclasses import replace
from pathlib import Path
from uuid import UUID, uuid4

import httpx
from eth_account import Account

from procuregraph.infrastructure.rails.x402.client import (
    OFFICIAL_FACILITATOR_URL,
    FacilitatorClient,
)
from procuregraph.infrastructure.rails.x402.outcome import PaymentSucceeded
from procuregraph.infrastructure.rails.x402.payload import (
    PaymentCall,
    PreparedPayload,
    atomic_to_minor,
    parse_payment_challenge,
)
from procuregraph.infrastructure.rails.x402.payment import X402PaymentEngine
from procuregraph.infrastructure.rails.x402.receipt import (
    ReceiptState,
    ReceiptVerifier,
    explorer_url,
)
from procuregraph.infrastructure.rails.x402.signer import ExactPayloadSigner

EXACTFLOW_AUDITION_PRICE_MINOR = 5
AUDITION_BODY: dict[str, object] = {
    "items": [{"id": "live-smoke-1", "text": "Invoice total is overdue."}]
}

REQUIRED_KEYS = ("X402_BUYER_PRIVATE_KEY", "X402_LIVE_RESOURCE_URL", "MONAD_RPC_URL")


class _UuidGenerator:
    def new_id(self) -> UUID:
        return uuid4()


class _MemoryPreparedStore:
    def __init__(self) -> None:
        self._values: dict[str, PreparedPayload] = {}

    async def load(self, idempotency_key: str) -> PreparedPayload | None:
        return self._values.get(idempotency_key)

    async def persist_first(
        self, idempotency_key: str, prepared: PreparedPayload
    ) -> PreparedPayload:
        return self._values.setdefault(idempotency_key, prepared)

    async def record_settlement(self, idempotency_key: str, tx_hash: str) -> None:
        self._values[idempotency_key] = replace(
            self._values[idempotency_key], settlement_tx_hash=tx_hash
        )


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _required_environment() -> dict[str, str]:
    values = {key: os.environ.get(key, "") for key in REQUIRED_KEYS}
    missing = [key for key, value in values.items() if not value]
    if missing:
        sys.stderr.write(f"x402 live smoke missing required keys: {', '.join(missing)}\n")
        raise SystemExit(2)
    return values


async def _wait_for_receipt(verifier: ReceiptVerifier, tx_hash: str) -> ReceiptState:
    for _attempt in range(20):
        state = await verifier.transaction_state(tx_hash)
        if state is not ReceiptState.UNKNOWN:
            return state
        await asyncio.sleep(0.5)
    return ReceiptState.UNKNOWN


async def _run(environment: dict[str, str]) -> int:
    facilitator_url = os.environ.get("X402_FACILITATOR_URL", OFFICIAL_FACILITATOR_URL)
    async with httpx.AsyncClient(timeout=20) as http:
        supported = await FacilitatorClient(http, facilitator_url).supported()
        if supported is None:
            sys.stderr.write(f"facilitator unavailable: {facilitator_url}\n")
            return 1
        challenge_response = await http.post(
            environment["X402_LIVE_RESOURCE_URL"], json=AUDITION_BODY
        )
        challenge_header = challenge_response.headers.get("PAYMENT-REQUIRED")
        if (
            challenge_response.status_code != httpx.codes.PAYMENT_REQUIRED
            or challenge_header is None
        ):
            sys.stderr.write("live resource did not issue an x402 payment challenge\n")
            return 1
        quoted_minor = atomic_to_minor(int(parse_payment_challenge(challenge_header).offer.amount))
        if quoted_minor != EXACTFLOW_AUDITION_PRICE_MINOR:
            sys.stderr.write(
                "live resource quote mismatch: "
                f"expected ${EXACTFLOW_AUDITION_PRICE_MINOR / 100:.2f}, "
                f"received ${quoted_minor / 100:.2f}\n"
            )
            return 1
        account = Account.from_key(environment["X402_BUYER_PRIVATE_KEY"])
        engine = X402PaymentEngine(
            http,
            ExactPayloadSigner(account),
            _MemoryPreparedStore(),
            _UuidGenerator(),
        )
        outcome = await engine.pay(
            PaymentCall(
                environment["X402_LIVE_RESOURCE_URL"],
                EXACTFLOW_AUDITION_PRICE_MINOR,
                "USD",
                AUDITION_BODY,
            ),
            f"live-smoke-{uuid4()}",
        )
        if not isinstance(outcome, PaymentSucceeded):
            sys.stderr.write(f"x402 live smoke did not settle: {outcome!r}\n")
            return 1
        state = await _wait_for_receipt(
            ReceiptVerifier(http, environment["MONAD_RPC_URL"]), outcome.tx_hash
        )
        sys.stdout.write(f"tx_hash={outcome.tx_hash}\n")
        sys.stdout.write(f"explorer={explorer_url(outcome.tx_hash)}\n")
        sys.stdout.write(f"receipt_state={state.value}\n")
        return 0 if state is ReceiptState.SETTLED else 1


def main() -> int:
    """Load local secrets and run the explicit live-only settlement smoke."""
    _load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    return asyncio.run(_run(_required_environment()))


if __name__ == "__main__":
    raise SystemExit(main())
