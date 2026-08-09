"""Bearer authentication for public API mutation routes.

Read-only routes (including health, metrics, ledger reads, and SSE) do not need
the operator secret. Rain webhooks remain protected by their signature verifier,
and mock rail protocol routes are development-only infrastructure rather than
public mutation commands.
"""

from __future__ import annotations

import hmac
import json
from typing import Final, cast

from starlette.types import ASGIApp, Receive, Scope, Send

_SAFE_METHODS: Final = frozenset({"GET", "HEAD", "OPTIONS"})
_PUBLIC_MUTATION_PREFIXES: Final = ("/missions", "/agents", "/prompt-versions")


def requires_api_auth(method: str, path: str) -> bool:
    """Return whether this public application route mutates operator-owned state."""
    return method.upper() not in _SAFE_METHODS and path.startswith(_PUBLIC_MUTATION_PREFIXES)


class ApiAuthMiddleware:
    """Fail closed unless a mutation carries the configured bearer secret."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not requires_api_auth(
            cast(str, scope.get("method", "")), cast(str, scope.get("path", ""))
        ):
            await self.app(scope, receive, send)
            return
        application = scope.get("app")
        state = getattr(application, "state", None)
        secret = cast(str, getattr(state, "api_auth_secret", ""))
        if not secret:
            await _error(send, 503, "auth_not_configured", "API authentication is unavailable")
            return
        supplied = _bearer(scope)
        if supplied is None or not hmac.compare_digest(supplied, secret):
            await _error(send, 401, "unauthorized", "a valid bearer token is required")
            return
        await self.app(scope, receive, send)


def _bearer(scope: Scope) -> str | None:
    for raw_name, raw_value in scope.get("headers", ()):
        if raw_name.lower() != b"authorization":
            continue
        value = raw_value.decode("latin-1")
        scheme, separator, token = value.partition(" ")
        if separator and scheme.lower() == "bearer" and token:
            return cast(str, token)
    return None


async def _error(send: Send, status: int, code: str, message: str) -> None:
    body = json.dumps({"error": {"code": code, "message": message}}).encode()
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode("ascii")),
                (b"www-authenticate", b"Bearer"),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


__all__ = ["ApiAuthMiddleware", "requires_api_auth"]
