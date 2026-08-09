"""Execute a provider's x402 challenge/sign/retry flow exactly once per claim."""

from __future__ import annotations

from typing import cast

import httpx
from x402.http.utils import decode_payment_response_header

from procuregraph.domain.shared.id_generator import IdGenerator
from procuregraph.infrastructure.rails.x402.errors import X402AdapterError
from procuregraph.infrastructure.rails.x402.outcome import (
    PaymentFailed,
    PaymentOutcome,
    PaymentSucceeded,
    PaymentUnknown,
)
from procuregraph.infrastructure.rails.x402.payload import (
    MONAD_NETWORK,
    USDC_ATOMIC_PER_MINOR,
    PaymentCall,
    PreparedPayload,
    PreparedPayloadStore,
    atomic_to_minor,
    parse_payment_challenge,
    payment_call_digest,
)
from procuregraph.infrastructure.rails.x402.signer import PayloadSigner

PAYMENT_REQUIRED = "PAYMENT-REQUIRED"
PAYMENT_SIGNATURE = "PAYMENT-SIGNATURE"
PAYMENT_RESPONSE = "PAYMENT-RESPONSE"


class X402PaymentEngine:
    """Pays one resource while persisting signed bytes before any paid retry."""

    def __init__(
        self,
        http: httpx.AsyncClient,
        signer: PayloadSigner,
        store: PreparedPayloadStore,
        ids: IdGenerator,
    ) -> None:
        self._http = http
        self._signer = signer
        self._store = store
        self._ids = ids

    async def pay(self, call: PaymentCall, idempotency_key: str) -> PaymentOutcome:
        """Execute or replay the canonical prepared payload for an operation claim."""
        if call.currency != "USD":
            return PaymentFailed("request", "x402 exact requires USD", False, False)
        digest = payment_call_digest(call)
        prepared = await self._store.load(idempotency_key)
        if prepared is not None:
            if prepared.request_digest != digest:
                return _replay_conflict()
            return await self._send_prepared(call, prepared, idempotency_key)
        return await self._pay_new(call, idempotency_key, digest)

    async def _pay_new(
        self, call: PaymentCall, idempotency_key: str, digest: str
    ) -> PaymentOutcome:
        response = await self._request_without_payment(call)
        if isinstance(response, PaymentFailed):
            return response
        prepared_or_failure = self._prepare(response, call, digest)
        if isinstance(prepared_or_failure, PaymentFailed):
            return prepared_or_failure
        canonical = await self._store.persist_first(idempotency_key, prepared_or_failure)
        if canonical.request_digest != digest:
            return _replay_conflict()
        return await self._send_prepared(call, canonical, idempotency_key)

    async def _request_without_payment(self, call: PaymentCall) -> httpx.Response | PaymentFailed:
        try:
            return await self._http.post(call.endpoint_url, json=dict(call.body))
        except httpx.HTTPError:
            return PaymentFailed("request", "provider request failed", True, False)

    def _prepare(
        self, response: httpx.Response, call: PaymentCall, digest: str
    ) -> PreparedPayload | PaymentFailed:
        if response.status_code != httpx.codes.PAYMENT_REQUIRED:
            return PaymentFailed(
                "challenge", "provider did not issue a payment challenge", False, False
            )
        header = response.headers.get(PAYMENT_REQUIRED)
        if header is None:
            return PaymentFailed("challenge", "PAYMENT-REQUIRED header is missing", False, False)
        try:
            challenge = parse_payment_challenge(header)
            amount_minor = atomic_to_minor(int(challenge.offer.amount))
        except (X402AdapterError, ValueError) as error:
            return PaymentFailed("challenge", str(error), False, False)
        if amount_minor > call.max_amount_minor:
            return PaymentFailed("budget", "offer exceeds the deterministic ceiling", False, False)
        payment_id = f"pay_{self._ids.new_id()}"
        try:
            signature_header = self._signer.sign(challenge, payment_id)
        except ValueError as error:
            return PaymentFailed("signature", str(error), False, False)
        return PreparedPayload(payment_id, digest, signature_header, amount_minor)

    async def _send_prepared(
        self, call: PaymentCall, prepared: PreparedPayload, idempotency_key: str
    ) -> PaymentOutcome:
        try:
            response = await self._http.post(
                call.endpoint_url,
                json=dict(call.body),
                headers={PAYMENT_SIGNATURE: prepared.signature_header.decode("ascii")},
            )
        except httpx.HTTPError:
            return _unknown(prepared)
        if response.status_code == httpx.codes.CONFLICT:
            return PaymentFailed("replay", "payment identifier payload conflict", False, False)
        if response.status_code == httpx.codes.PAYMENT_REQUIRED:
            return PaymentFailed("payment", "signed payment was rejected", False, False)
        if not response.is_success:
            return _unknown(prepared)
        return await self._settled_outcome(response, prepared, idempotency_key)

    async def _settled_outcome(
        self, response: httpx.Response, prepared: PreparedPayload, idempotency_key: str
    ) -> PaymentOutcome:
        header = response.headers.get(PAYMENT_RESPONSE)
        if header is None:
            return _unknown(prepared)
        try:
            settlement = decode_payment_response_header(header)
        except (ValueError, TypeError, UnicodeError):
            return _unknown(prepared)
        if not settlement.success:
            reason = settlement.error_reason or "facilitator rejected settlement"
            return PaymentFailed("settlement", reason, False, False)
        expected_amount = str(prepared.amount_minor * USDC_ATOMIC_PER_MINOR)
        if settlement.network != MONAD_NETWORK or settlement.amount not in (None, expected_amount):
            return _unknown(prepared)
        await self._store.record_settlement(idempotency_key, settlement.transaction)
        return PaymentSucceeded(
            payment_id=prepared.payment_id,
            amount_minor=prepared.amount_minor,
            tx_hash=settlement.transaction,
            provider_payload=_json_object(response),
        )


def _replay_conflict() -> PaymentFailed:
    return PaymentFailed("replay", "idempotency key payload mismatch", False, False)


def _unknown(prepared: PreparedPayload) -> PaymentUnknown:
    return PaymentUnknown(prepared.payment_id, "paid request outcome is unknown")


def _json_object(response: httpx.Response) -> dict[str, object]:
    decoded = cast(object, response.json())
    if not isinstance(decoded, dict):
        return {"value": decoded}
    return {str(key): value for key, value in decoded.items()}
