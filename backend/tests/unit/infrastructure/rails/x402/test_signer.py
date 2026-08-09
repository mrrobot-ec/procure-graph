from __future__ import annotations

from conftest import ASSET, PAYMENT_ID, challenge_header
from eth_account import Account
from x402.http.utils import decode_payment_signature_header
from x402.schemas import PaymentPayload

from procuregraph.infrastructure.rails.x402.payload import parse_payment_challenge
from procuregraph.infrastructure.rails.x402.signer import ExactPayloadSigner


def test_sdk_signer_builds_eip3009_payload_and_echoes_offer_domain() -> None:
    account = Account.from_key("0x" + "11" * 32)
    signer = ExactPayloadSigner(account)

    header = signer.sign(parse_payment_challenge(challenge_header()), PAYMENT_ID)
    payload = decode_payment_signature_header(header.decode("ascii"))

    assert isinstance(payload, PaymentPayload)
    assert payload.accepted.extra == {"name": "USDC", "version": "2"}
    assert payload.accepted.asset == ASSET
    assert payload.payload["authorization"]["from"] == account.address
    assert payload.payload["authorization"]["value"] == "10000"
    assert len(payload.payload["authorization"]["nonce"]) == 66
    assert payload.payload["signature"].startswith("0x")
    assert payload.extensions["payment-identifier"]["info"]["id"] == PAYMENT_ID


def test_signer_adds_identifier_declaration_when_server_omits_it() -> None:
    challenge = parse_payment_challenge(challenge_header())
    challenge.required.extensions = {}
    payload = decode_payment_signature_header(
        ExactPayloadSigner(Account.from_key("0x" + "22" * 32)).sign(challenge, PAYMENT_ID).decode()
    )

    assert isinstance(payload, PaymentPayload)
    assert payload.extensions["payment-identifier"]["info"] == {
        "required": False,
        "id": PAYMENT_ID,
    }


def test_signer_repairs_malformed_identifier_info() -> None:
    challenge = parse_payment_challenge(challenge_header())
    challenge.required.extensions = {"payment-identifier": {"info": "bad"}}
    payload = decode_payment_signature_header(
        ExactPayloadSigner(Account.from_key("0x" + "33" * 32)).sign(challenge, PAYMENT_ID).decode()
    )

    assert isinstance(payload, PaymentPayload)
    assert payload.extensions["payment-identifier"]["info"] == {
        "required": False,
        "id": PAYMENT_ID,
    }
