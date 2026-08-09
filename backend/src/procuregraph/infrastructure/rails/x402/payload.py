"""Parse x402 v2 challenges and hold byte-stable prepared payments."""

from __future__ import annotations

import binascii
import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from x402.http.utils import decode_payment_required_header
from x402.schemas import PaymentRequired, PaymentRequirements

from procuregraph.infrastructure.rails.x402.errors import (
    InvalidChallengeError,
    UnsupportedOfferError,
)

MONAD_NETWORK = "eip155:10143"
EXACT_SCHEME = "exact"
MONAD_TESTNET_USDC = "0x534b2f3A21130d7a60830c2Df862319e593943A3"
USDC_ATOMIC_PER_MINOR = 10_000
X402_VERSION = 2


@dataclass(frozen=True)
class PaymentCall:
    """One provider call with a deterministic USD minor-unit ceiling."""

    endpoint_url: str
    max_amount_minor: int
    currency: str
    body: Mapping[str, object]


@dataclass(frozen=True)
class PaymentChallenge:
    """A validated v2 challenge and its selected exact Monad offer."""

    required: PaymentRequired
    offer: PaymentRequirements


@dataclass(frozen=True)
class PreparedPayload:
    """The exact signed header bytes persisted before an external call."""

    payment_id: str
    request_digest: str
    signature_header: bytes
    amount_minor: int
    settlement_tx_hash: str | None = None


class PreparedPayloadStore(Protocol):
    """Persists signed bytes before send and returns the first canonical payload."""

    async def load(self, idempotency_key: str) -> PreparedPayload | None:
        """Load the canonical payload for a claimed rail operation."""
        ...

    async def persist_first(
        self, idempotency_key: str, prepared: PreparedPayload
    ) -> PreparedPayload:
        """Persist before acting; return the prior value when already claimed."""
        ...

    async def record_settlement(self, idempotency_key: str, tx_hash: str) -> None:
        """Attach settlement evidence to the canonical prepared operation."""
        ...


def parse_payment_challenge(header_value: str) -> PaymentChallenge:
    """Decode PAYMENT-REQUIRED and select exact USDC on Monad testnet."""
    try:
        decoded = decode_payment_required_header(header_value)
    except (ValueError, TypeError, UnicodeError, binascii.Error) as error:
        raise InvalidChallengeError("invalid PAYMENT-REQUIRED header") from error
    if not isinstance(decoded, PaymentRequired) or decoded.x402_version != X402_VERSION:
        raise InvalidChallengeError("PAYMENT-REQUIRED must use x402 v2")
    matching = [
        offer
        for offer in decoded.accepts
        if offer.scheme == EXACT_SCHEME and offer.network == MONAD_NETWORK
    ]
    if not matching:
        raise UnsupportedOfferError("challenge has no exact/eip155:10143 offer")
    offer = matching[0]
    _validate_offer(offer)
    return PaymentChallenge(required=decoded, offer=offer)


def atomic_to_minor(amount_atomic: int) -> int:
    """Convert six-decimal USDC atomic units to integer USD cents."""
    amount_minor, remainder = divmod(amount_atomic, USDC_ATOMIC_PER_MINOR)
    if remainder:
        raise InvalidChallengeError("USDC amount must have cent precision")
    return amount_minor


def payment_call_digest(call: PaymentCall) -> str:
    """Hash the logical request so an idempotency key cannot change meaning."""
    canonical = json.dumps(
        {
            "body": dict(call.body),
            "currency": call.currency,
            "endpoint_url": call.endpoint_url,
            "max_amount_minor": call.max_amount_minor,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    return hashlib.sha256(canonical).hexdigest()


def _validate_offer(offer: PaymentRequirements) -> None:
    if offer.asset.lower() != MONAD_TESTNET_USDC.lower():
        raise UnsupportedOfferError("exact Monad offer must use testnet USDC")
    try:
        amount = int(offer.amount)
    except ValueError as error:
        raise InvalidChallengeError("offer amount must be integer atomic units") from error
    if amount <= 0:
        raise InvalidChallengeError("offer amount must be positive")
    if not isinstance(offer.extra.get("name"), str) or not isinstance(
        offer.extra.get("version"), str
    ):
        raise InvalidChallengeError("offer must declare its EIP-712 domain")
    transfer_method = offer.extra.get("assetTransferMethod")
    if transfer_method not in (None, "eip3009"):
        raise UnsupportedOfferError("exact offer must use EIP-3009")
    atomic_to_minor(amount)
