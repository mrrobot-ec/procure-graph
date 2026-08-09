"""Shared PostgreSQL replay claims for multi-process provider correctness."""

from __future__ import annotations

import asyncio
import json
import re
from typing import cast

import asyncpg  # type: ignore[import-untyped]  # adapter dependency has no PEP 561 marker

from .port import CachedReply, ClaimResult, ClaimStatus

_CLAIM = """
INSERT INTO x402_replay (scope, payment_id, request_hash, status, response)
VALUES ($1, $2, $3, 'in_progress', NULL)
ON CONFLICT (scope, payment_id) DO NOTHING
RETURNING TRUE
"""

_READ_WINNER = """
SELECT request_hash, status, response
FROM x402_replay
WHERE scope = $1 AND payment_id = $2
"""

_FINALIZE = """
UPDATE x402_replay
SET status = 'completed', response = $4::jsonb
WHERE scope = $1
  AND payment_id = $2
  AND request_hash = $3
  AND status = 'in_progress'
RETURNING TRUE
"""

_RELEASE = """
DELETE FROM x402_replay
WHERE scope = $1
  AND payment_id = $2
  AND request_hash = $3
  AND status = 'in_progress'
RETURNING TRUE
"""

_SQLALCHEMY_DRIVER = re.compile(r"^postgresql\+[^:]+://")


class PostgresReplayStore:
    """Pool-backed store with atomic database-level claim and CAS semantics."""

    def __init__(self, dsn: str) -> None:
        self._dsn = _SQLALCHEMY_DRIVER.sub("postgresql://", dsn)
        self._pool: asyncpg.Pool | None = None
        self._pool_lock = asyncio.Lock()

    async def claim(self, scope: str, payment_id: str, request_hash: str) -> ClaimResult:
        """Insert the first claim atomically, then read the durable winner."""
        pool = await self._get_pool()
        async with pool.acquire() as connection, connection.transaction():
            inserted = await connection.fetchval(_CLAIM, scope, payment_id, request_hash)
            winner = cast(
                asyncpg.Record,
                await connection.fetchrow(_READ_WINNER, scope, payment_id),
            )
        if inserted is True:
            return ClaimResult(ClaimStatus.CLAIMED)
        winner_hash = cast(str, winner["request_hash"])
        if winner_hash != request_hash:
            return ClaimResult(ClaimStatus.CONFLICT)
        status = cast(str, winner["status"])
        if status == ClaimStatus.IN_PROGRESS:
            return ClaimResult(ClaimStatus.IN_PROGRESS)
        return ClaimResult(ClaimStatus.COMPLETED, _decode_reply(winner["response"]))

    async def finalize(
        self, scope: str, payment_id: str, request_hash: str, reply: CachedReply
    ) -> bool:
        """CAS the matching in-progress row to completed with a JSON reply."""
        pool = await self._get_pool()
        encoded = json.dumps(
            {
                "body": dict(reply.body),
                "payment_response_header": reply.payment_response_header,
                "status_code": reply.status_code,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        async with pool.acquire() as connection:
            updated = await connection.fetchval(_FINALIZE, scope, payment_id, request_hash, encoded)
        return updated is True

    async def release(self, scope: str, payment_id: str, request_hash: str) -> bool:
        """Delete only the matching in-progress claim."""
        pool = await self._get_pool()
        async with pool.acquire() as connection:
            released = await connection.fetchval(_RELEASE, scope, payment_id, request_hash)
        return released is True

    async def close(self) -> None:
        """Close this process's connection pool if it was opened."""
        if self._pool is not None:
            await self._pool.close()
            self._pool = None

    async def _get_pool(self) -> asyncpg.Pool:
        if self._pool is not None:
            return self._pool
        async with self._pool_lock:
            if self._pool is None:
                self._pool = await asyncpg.create_pool(self._dsn, min_size=1, max_size=5)
        return self._pool


def _decode_reply(raw: object) -> CachedReply:
    decoded: object = json.loads(cast(str, raw))
    if not isinstance(decoded, dict):
        raise TypeError("x402_replay.response must be a JSON object")
    body = decoded.get("body")
    header = decoded.get("payment_response_header")
    status_code = decoded.get("status_code", 200)
    if (
        not isinstance(body, dict)
        or not isinstance(header, str)
        or not isinstance(status_code, int)
        or isinstance(status_code, bool)
    ):
        raise TypeError("x402_replay.response has an invalid cached-reply shape")
    return CachedReply(
        body=cast(dict[str, object], body),
        payment_response_header=header,
        status_code=status_code,
    )
