"""In-process ASGI facilitator implementing the v2 contract for local tests."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import cast

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route
from starlette.types import Receive, Scope, Send

from procuregraph.infrastructure.rails.x402.payload import EXACT_SCHEME, MONAD_NETWORK


@dataclass(frozen=True)
class _Claim:
    payment_id: str
    body: Mapping[str, object]


class LocalMockFacilitator:
    """Canned verify/settle service with payment-identifier replay protection."""

    def __init__(self) -> None:
        self._digests: dict[str, str] = {}
        self._transactions: dict[str, str] = {}
        self._app = Starlette(
            routes=[
                Route("/supported", self._supported, methods=["GET"]),
                Route("/verify", self._verify, methods=["POST"]),
                Route("/settle", self._settle, methods=["POST"]),
            ]
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        await self._app(scope, receive, send)

    async def _supported(self, request: Request) -> Response:
        del request
        return JSONResponse(
            {
                "kinds": [
                    {
                        "x402Version": 2,
                        "scheme": EXACT_SCHEME,
                        "network": MONAD_NETWORK,
                    }
                ],
                "extensions": ["payment-identifier"],
                "signers": {"eip155": ["0x4444444444444444444444444444444444444444"]},
            }
        )

    async def _verify(self, request: Request) -> Response:
        claim = await self._claim(request)
        if isinstance(claim, Response):
            return claim
        transaction = self._transactions.get(claim.payment_id)
        if transaction is not None:
            return JSONResponse(
                {
                    "isValid": False,
                    "invalidReason": "nonce_already_used",
                    "payer": _payer(claim.body),
                    "extra": {"transaction": transaction},
                }
            )
        return JSONResponse({"isValid": True, "payer": _payer(claim.body)})

    async def _settle(self, request: Request) -> Response:
        claim = await self._claim(request)
        if isinstance(claim, Response):
            return claim
        transaction = self._transactions.setdefault(
            claim.payment_id, "0x" + hashlib.sha256(claim.payment_id.encode()).hexdigest()
        )
        accepted = _accepted(claim.body)
        return JSONResponse(
            {
                "success": True,
                "payer": _payer(claim.body),
                "transaction": transaction,
                "network": accepted.get("network", MONAD_NETWORK),
                "amount": accepted.get("amount", "0"),
            }
        )

    async def _claim(self, request: Request) -> _Claim | Response:
        try:
            decoded = cast(object, await request.json())
        except (json.JSONDecodeError, UnicodeError):
            return JSONResponse({"error": "invalid JSON"}, status_code=400)
        if not isinstance(decoded, dict):
            return JSONResponse({"error": "invalid request"}, status_code=400)
        body = {str(key): value for key, value in decoded.items()}
        payment_id = _payment_id(body)
        if payment_id is None:
            return JSONResponse({"error": "payment identifier required"}, status_code=400)
        payload = body.get("paymentPayload")
        digest = hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        existing = self._digests.setdefault(payment_id, digest)
        if existing != digest:
            return JSONResponse({"error": "payment identifier conflict"}, status_code=409)
        return _Claim(payment_id, body)


def _payment_id(body: Mapping[str, object]) -> str | None:
    payload = body.get("paymentPayload")
    if not isinstance(payload, dict):
        return None
    extensions = payload.get("extensions")
    if not isinstance(extensions, dict):
        return None
    extension = extensions.get("payment-identifier")
    if not isinstance(extension, dict):
        return None
    info = extension.get("info")
    if not isinstance(info, dict):
        return None
    payment_id = info.get("id")
    return payment_id if isinstance(payment_id, str) else None


def _accepted(body: Mapping[str, object]) -> Mapping[str, object]:
    payload = cast(dict[str, object], body["paymentPayload"])
    accepted = payload.get("accepted")
    return accepted if isinstance(accepted, dict) else {}


def _payer(body: Mapping[str, object]) -> str:
    payload = cast(dict[str, object], body["paymentPayload"])
    inner = payload.get("payload")
    if not isinstance(inner, dict):
        return ""
    authorization = inner.get("authorization")
    if not isinstance(authorization, dict):
        return ""
    payer = authorization.get("from")
    return payer if isinstance(payer, str) else ""
