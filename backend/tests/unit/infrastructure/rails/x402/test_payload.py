from __future__ import annotations

import base64
import json

import pytest
from conftest import (
    ASSET,
    SELLER,
    challenge_header,
    malformed_offer_header,
)
from x402.http.utils import encode_payment_required_header
from x402.schemas import PaymentRequired, PaymentRequirements

from procuregraph.infrastructure.rails.x402.errors import (
    InvalidChallengeError,
    UnsupportedOfferError,
)
from procuregraph.infrastructure.rails.x402.payload import (
    PaymentCall,
    atomic_to_minor,
    parse_payment_challenge,
    payment_call_digest,
)


def test_parses_v2_exact_monad_offer() -> None:
    challenge = parse_payment_challenge(challenge_header())

    assert challenge.offer.scheme == "exact"
    assert challenge.offer.network == "eip155:10143"
    assert challenge.offer.extra == {"name": "USDC", "version": "2"}


def test_rejects_offer_missing_network() -> None:
    with pytest.raises(InvalidChallengeError, match="PAYMENT-REQUIRED"):
        parse_payment_challenge(malformed_offer_header())


@pytest.mark.parametrize(
    ("requirement", "reason"),
    [
        (
            PaymentRequirements(
                scheme="upto",
                network="eip155:10143",
                amount="10000",
                asset=ASSET,
                pay_to=SELLER,
                max_timeout_seconds=60,
                extra={"name": "USDC", "version": "2"},
            ),
            "exact/eip155:10143",
        ),
        (
            PaymentRequirements(
                scheme="exact",
                network="eip155:10143",
                amount="10000",
                asset="0x3333333333333333333333333333333333333333",
                pay_to=SELLER,
                max_timeout_seconds=60,
                extra={"name": "USDC", "version": "2"},
            ),
            "USDC",
        ),
        (
            PaymentRequirements(
                scheme="exact",
                network="eip155:10143",
                amount="0",
                asset=ASSET,
                pay_to=SELLER,
                max_timeout_seconds=60,
                extra={"name": "USDC", "version": "2"},
            ),
            "positive",
        ),
        (
            PaymentRequirements(
                scheme="exact",
                network="eip155:10143",
                amount="not-an-int",
                asset=ASSET,
                pay_to=SELLER,
                max_timeout_seconds=60,
                extra={"name": "USDC", "version": "2"},
            ),
            "atomic",
        ),
        (
            PaymentRequirements(
                scheme="exact",
                network="eip155:10143",
                amount="10000",
                asset=ASSET,
                pay_to=SELLER,
                max_timeout_seconds=60,
                extra={},
            ),
            "domain",
        ),
        (
            PaymentRequirements(
                scheme="exact",
                network="eip155:10143",
                amount="10000",
                asset=ASSET,
                pay_to=SELLER,
                max_timeout_seconds=60,
                extra={
                    "name": "USDC",
                    "version": "2",
                    "assetTransferMethod": "permit2",
                },
            ),
            "EIP-3009",
        ),
    ],
)
def test_rejects_unsupported_or_malformed_offers(requirement, reason: str) -> None:
    header = encode_payment_required_header(
        PaymentRequired(x402_version=2, accepts=[requirement], extensions={})
    )

    with pytest.raises((InvalidChallengeError, UnsupportedOfferError), match=reason):
        parse_payment_challenge(header)


def test_rejects_non_v2_and_invalid_base64() -> None:
    raw = json.dumps({"x402Version": 1, "accepts": []}).encode()
    with pytest.raises(InvalidChallengeError):
        parse_payment_challenge(base64.b64encode(raw).decode())
    with pytest.raises(InvalidChallengeError):
        parse_payment_challenge("not-base64")


def test_atomic_units_convert_only_at_cent_precision() -> None:
    assert atomic_to_minor(20_000) == 2
    with pytest.raises(InvalidChallengeError, match="cent precision"):
        atomic_to_minor(10_001)


def test_call_digest_is_canonical_and_sensitive() -> None:
    left = PaymentCall("https://provider.test", 25, "USD", {"b": "2", "a": "1"})
    right = PaymentCall("https://provider.test", 25, "USD", {"a": "1", "b": "2"})
    changed = PaymentCall("https://provider.test", 26, "USD", {"a": "1", "b": "2"})

    assert payment_call_digest(left) == payment_call_digest(right)
    assert payment_call_digest(left) != payment_call_digest(changed)
