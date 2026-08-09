"""Builders for PAYMENT-SIGNATURE headers used across gate and router tests."""

import httpx
from x402.extensions.payment_identifier import PAYMENT_IDENTIFIER
from x402.http.constants import PAYMENT_REQUIRED_HEADER
from x402.http.utils import (
    decode_payment_required_header,
    encode_payment_signature_header,
)
from x402.schemas import PaymentPayload, PaymentRequired

DUMMY_SIGNATURE = "0x" + "11" * 65


def decode_challenge(challenge: httpx.Response) -> PaymentRequired:
    required = decode_payment_required_header(challenge.headers[PAYMENT_REQUIRED_HEADER])
    assert isinstance(required, PaymentRequired)
    return required


def payment_payload_for(
    challenge: httpx.Response,
    payment_id: str | None,
    nonce: str = "0x" + "22" * 32,
) -> PaymentPayload:
    """Build a v2 exact-scheme payload answering the given 402 challenge."""
    accepted = decode_challenge(challenge).accepts[0]
    extensions = (
        {PAYMENT_IDENTIFIER: {"info": {"required": True, "id": payment_id}}}
        if payment_id is not None
        else None
    )
    return PaymentPayload(
        payload={
            "signature": DUMMY_SIGNATURE,
            "authorization": {
                "from": "0xPayer",
                "to": accepted.pay_to,
                "value": accepted.amount,
                "validAfter": "0",
                "validBefore": "9999999999",
                "nonce": nonce,
            },
        },
        accepted=accepted,
        extensions=extensions,
    )


def payment_signature_for(
    challenge: httpx.Response,
    payment_id: str | None,
    nonce: str = "0x" + "22" * 32,
) -> str:
    """Encode the PAYMENT-SIGNATURE header answering the given 402 challenge."""
    return encode_payment_signature_header(payment_payload_for(challenge, payment_id, nonce))
