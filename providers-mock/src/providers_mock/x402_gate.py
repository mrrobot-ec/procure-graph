"""x402 v2 payment gate guarding a paid provider endpoint.

Implements the async x402ResourceServer pattern (docs/research/02 §c): 402
challenge with a PAYMENT-REQUIRED header, facilitator verify, run the paid
job, facilitator settle, reply with a PAYMENT-RESPONSE header. Layered on top
is the payment-identifier extension's dedup contract (docs/research/02 §a):
same id + same payload -> cached replay; same id + different payload -> 409;
missing/invalid id -> 400 (the extension is advertised as required).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import cast

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from x402 import x402ResourceServer
from x402.extensions.payment_identifier import (
    PAYMENT_IDENTIFIER,
    declare_payment_identifier_extension,
    extract_payment_identifier,
)
from x402.http import FacilitatorConfig, HTTPFacilitatorClient
from x402.http.constants import (
    PAYMENT_REQUIRED_HEADER,
    PAYMENT_RESPONSE_HEADER,
    PAYMENT_SIGNATURE_HEADER,
)
from x402.http.utils import (
    decode_payment_signature_header,
    encode_payment_required_header,
    encode_payment_response_header,
)
from x402.mechanisms.evm.exact import ExactEvmServerScheme
from x402.schemas import (
    AssetAmount,
    PaymentPayload,
    PaymentRequirements,
    ResourceConfig,
    ResourceInfo,
    SettleResponse,
)

from .dedup.port import CachedReply, ClaimResult, ClaimStatus, ReplayStore

MONAD_TESTNET = "eip155:10143"
USDC_MONAD_TESTNET = "0x534b2f3A21130d7a60830c2Df862319e593943A3"
USDC_EIP712_DOMAIN = {"name": "USDC", "version": "2"}

PaidJob = Callable[[], Awaitable[Mapping[str, object]]]


@dataclass(frozen=True)
class X402EndpointConfig:
    """Offer terms for one paid endpoint (exact scheme on Monad testnet USDC)."""

    scope: str
    facilitator_url: str
    pay_to: str
    price_atomic: int
    description: str


@dataclass(frozen=True)
class _ClaimedPayment:
    request: Request
    requirements: list[PaymentRequirements]
    payload: PaymentPayload
    payment_id: str
    request_hash: str


def _canonical_payload_hash(payload: PaymentPayload) -> str:
    dumped = payload.model_dump(by_alias=True, exclude_none=True)
    canonical = json.dumps(dumped, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def _decode_v2_payload(header: str) -> PaymentPayload | None:
    # Any malformed header is a client error answered with a re-challenge.
    try:
        decoded = decode_payment_signature_header(header)
    except Exception:
        return None
    return decoded if isinstance(decoded, PaymentPayload) else None


class X402PaymentGate:
    """Runs the full x402 v2 exact-scheme payment protocol for one endpoint.

    Invariant: the paid job runs and the reply is cached only after the
    facilitator verified the payment, and the reply is returned only after a
    successful settlement.
    """

    def __init__(self, config: X402EndpointConfig, store: ReplayStore) -> None:
        self._config = config
        self._store = store
        self._facilitator = HTTPFacilitatorClient(FacilitatorConfig(url=config.facilitator_url))
        self._server = x402ResourceServer(self._facilitator)
        # vendor boundary: the SDK's ExactEvmScheme.__init__ lacks annotations
        self._server.register(MONAD_TESTNET, ExactEvmServerScheme())  # type: ignore[no-untyped-call]
        self._initialized = False
        self._initialization_lock = asyncio.Lock()
        self._resource_config = ResourceConfig(
            scheme="exact",
            network=MONAD_TESTNET,
            pay_to=config.pay_to,
            price=AssetAmount(
                amount=str(config.price_atomic),
                asset=USDC_MONAD_TESTNET,
                extra=dict(USDC_EIP712_DOMAIN),
            ),
            max_timeout_seconds=60,
        )

    async def process(self, request: Request, job: PaidJob) -> Response:
        """Gate one request: challenge, dedup, verify, run the job, settle."""
        requirements = await self._requirements()
        header = request.headers.get(PAYMENT_SIGNATURE_HEADER)
        payload = _decode_v2_payload(header) if header is not None else None
        if payload is None:
            error = (
                "payment required"
                if header is None
                else "invalid or non-v2 PAYMENT-SIGNATURE header"
            )
            return await self._challenge(request, requirements, error)
        payment_id = extract_payment_identifier(payload)
        if payment_id is None:
            return _bad_request("a valid payment-identifier extension id is required")
        payload_hash = _canonical_payload_hash(payload)
        claim = await self._store.claim(self._config.scope, payment_id, payload_hash)
        if claim.status is not ClaimStatus.CLAIMED:
            return _existing_claim_response(claim)
        return await self._run_claimed(
            _ClaimedPayment(request, requirements, payload, payment_id, payload_hash), job
        )

    async def _requirements(self) -> list[PaymentRequirements]:
        await self._ensure_initialized()
        return self._server.build_payment_requirements(self._resource_config)

    async def _ensure_initialized(self) -> None:
        """Fetch capabilities once without blocking the event loop.

        The x402 SDK exposes a synchronous ``initialize`` method.  A lock makes
        concurrent first requests share one off-thread capability fetch.
        """
        if self._initialized:
            return
        async with self._initialization_lock:
            if not self._initialized:
                await asyncio.to_thread(self._server.initialize)
                self._initialized = True

    async def aclose(self) -> None:
        """Close the facilitator transport owned by this gate."""
        await self._facilitator.aclose()

    async def _challenge(
        self,
        request: Request,
        requirements: list[PaymentRequirements],
        error: str,
    ) -> Response:
        required = await self._server.create_payment_required_response(
            requirements,
            resource=ResourceInfo(url=str(request.url), description=self._config.description),
            error=error,
            extensions={PAYMENT_IDENTIFIER: declare_payment_identifier_extension(required=True)},
        )
        return JSONResponse(
            content=required.model_dump(by_alias=True, exclude_none=True),
            status_code=402,
            headers={PAYMENT_REQUIRED_HEADER: encode_payment_required_header(required)},
        )

    async def _run_claimed(
        self,
        claimed: _ClaimedPayment,
        job: PaidJob,
    ) -> Response:
        finalized = False
        try:
            verify = await self._server.verify_payment(claimed.payload, claimed.requirements[0])
            if not verify.is_valid:
                return await self._challenge(
                    claimed.request,
                    claimed.requirements,
                    verify.invalid_reason or "payment verification failed",
                )
            body = await job()
            settle = await self._server.settle_payment(claimed.payload, claimed.requirements[0])
            if not settle.success:
                return _settle_failure(settle)
            reply = CachedReply(
                body=body,
                payment_response_header=encode_payment_response_header(settle),
            )
            finalized = await self._store.finalize(
                self._config.scope, claimed.payment_id, claimed.request_hash, reply
            )
            return _cached_reply_response(reply) if finalized else _in_progress_response()
        finally:
            if not finalized:
                await self._store.release(
                    self._config.scope, claimed.payment_id, claimed.request_hash
                )


def _bad_request(error: str) -> Response:
    return JSONResponse(content={"error": error}, status_code=400)


def _existing_claim_response(claim: ClaimResult) -> Response:
    if claim.status is ClaimStatus.CONFLICT:
        return JSONResponse(
            content={"error": "payment-identifier already used with a different payload"},
            status_code=409,
        )
    if claim.status is ClaimStatus.IN_PROGRESS:
        return _in_progress_response()
    return _cached_reply_response(cast(CachedReply, claim.reply))


def _cached_reply_response(cached: CachedReply) -> Response:
    return JSONResponse(
        content=dict(cached.body),
        status_code=200,
        headers={PAYMENT_RESPONSE_HEADER: cached.payment_response_header},
    )


def _in_progress_response() -> Response:
    return JSONResponse(
        content={"error": "payment-identifier is in progress; retry later"},
        status_code=409,
        headers={"Retry-After": "1"},
    )


def _settle_failure(settle: SettleResponse) -> Response:
    return JSONResponse(
        content={"error": settle.error_reason or "settlement failed"},
        status_code=402,
        headers={PAYMENT_RESPONSE_HEADER: encode_payment_response_header(settle)},
    )
