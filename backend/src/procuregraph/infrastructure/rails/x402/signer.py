"""Create exact EIP-3009 signatures through the pinned x402 SDK."""

from __future__ import annotations

import copy
from typing import Protocol, cast

from eth_account.signers.local import LocalAccount
from x402.http.utils import encode_payment_signature_header
from x402.mechanisms.evm.exact.client import ExactEvmScheme
from x402.mechanisms.evm.signers import EthAccountSigner
from x402.schemas import PaymentPayload

from procuregraph.infrastructure.rails.x402.payload import PaymentChallenge

PAYMENT_IDENTIFIER = "payment-identifier"


class PayloadSigner(Protocol):
    """Signs one selected v2 offer and returns its encoded header bytes."""

    def sign(self, challenge: PaymentChallenge, payment_id: str) -> bytes:
        """Return the exact PAYMENT-SIGNATURE bytes to persist and reuse."""
        ...


class ExactPayloadSigner:
    """Pinned-SDK EIP-3009 signer that echoes the offer's EIP-712 domain."""

    def __init__(self, account: LocalAccount) -> None:
        self._scheme = ExactEvmScheme(EthAccountSigner(account))

    def sign(self, challenge: PaymentChallenge, payment_id: str) -> bytes:
        extensions = _payment_identifier_extensions(challenge, payment_id)
        inner = self._scheme.create_payment_payload(challenge.offer, extensions=extensions)
        inner.pop("__extensions", None)
        payload = PaymentPayload(
            x402_version=2,
            payload=inner,
            accepted=challenge.offer,
            resource=challenge.required.resource,
            extensions=extensions,
        )
        return encode_payment_signature_header(payload).encode("ascii")


def _payment_identifier_extensions(
    challenge: PaymentChallenge, payment_id: str
) -> dict[str, object]:
    extensions: dict[str, object] = copy.deepcopy(challenge.required.extensions or {})
    candidate_extension = extensions.get(PAYMENT_IDENTIFIER)
    if isinstance(candidate_extension, dict):
        extension = {str(key): cast(object, value) for key, value in candidate_extension.items()}
    else:
        extension = {}
    candidate_info = extension.get("info")
    if isinstance(candidate_info, dict):
        info: dict[str, object] = {
            str(key): cast(object, value) for key, value in candidate_info.items()
        }
    else:
        info = {"required": False}
    info["id"] = payment_id
    extension["info"] = info
    extensions[PAYMENT_IDENTIFIER] = extension
    return extensions
