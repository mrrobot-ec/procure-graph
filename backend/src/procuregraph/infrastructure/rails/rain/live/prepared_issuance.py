"""Sealed, first-writer-wins scoped-card request persistence."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import Protocol, cast

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from procuregraph.infrastructure.db.tables import rail_operations
from procuregraph.infrastructure.rails.rain.live.mapper import RainHttpRequest
from procuregraph.infrastructure.rails.x402.crypto import seal, unseal


@dataclass(frozen=True, slots=True)
class PreparedRainIssuance:
    method: str
    path: str
    payload: dict[str, object]
    headers: dict[str, str]

    @classmethod
    def from_request(cls, request: RainHttpRequest) -> PreparedRainIssuance:
        if request.payload is None or request.headers is None:
            raise ValueError("scoped issuance requires exact payload and headers")
        return cls(request.method, request.path, dict(request.payload), dict(request.headers))

    def to_request(self) -> RainHttpRequest:
        return RainHttpRequest(
            self.method,
            self.path,
            payload=dict(self.payload),
            headers=dict(self.headers),
        )


class PreparedRainIssuanceStore(Protocol):
    async def load(self, idempotency_key: str) -> PreparedRainIssuance | None: ...

    async def persist_first(
        self, idempotency_key: str, prepared: PreparedRainIssuance
    ) -> PreparedRainIssuance: ...


def _encode(prepared: PreparedRainIssuance) -> bytes:
    return json.dumps(asdict(prepared), sort_keys=True, separators=(",", ":")).encode("utf-8")


def _decode(raw: bytes) -> PreparedRainIssuance:
    decoded = cast("dict[str, object]", json.loads(raw.decode("utf-8")))
    return PreparedRainIssuance(
        method=cast(str, decoded["method"]),
        path=cast(str, decoded["path"]),
        payload=cast(dict[str, object], decoded["payload"]),
        headers=cast(dict[str, str], decoded["headers"]),
    )


class SqlPreparedRainIssuanceStore:
    def __init__(self, session: AsyncSession, secret: bytes) -> None:
        self._session = session
        self._secret = secret

    async def load(self, idempotency_key: str) -> PreparedRainIssuance | None:
        sealed = await self._session.scalar(
            select(rail_operations.c.prepared_payload).where(
                rail_operations.c.rail == "rain",
                rail_operations.c.operation_type == "issue_card",
                rail_operations.c.idempotency_key == idempotency_key,
            )
        )
        return _decode(unseal(self._secret, sealed)) if sealed is not None else None

    async def persist_first(
        self, idempotency_key: str, prepared: PreparedRainIssuance
    ) -> PreparedRainIssuance:
        await self._session.execute(
            update(rail_operations)
            .where(
                rail_operations.c.rail == "rain",
                rail_operations.c.operation_type == "issue_card",
                rail_operations.c.idempotency_key == idempotency_key,
                rail_operations.c.prepared_payload.is_(None),
            )
            .values(
                status="prepared",
                prepared_payload=seal(self._secret, _encode(prepared)),
            )
        )
        canonical = await self.load(idempotency_key)
        if canonical is None:
            raise RuntimeError("scoped issuance has no durable issue-card operation claim")
        return canonical


class SessionScopedPreparedRainIssuanceStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], secret: bytes) -> None:
        self._sessions = sessions
        self._secret = secret

    async def load(self, idempotency_key: str) -> PreparedRainIssuance | None:
        async with self._sessions() as session:
            return await SqlPreparedRainIssuanceStore(session, self._secret).load(idempotency_key)

    async def persist_first(
        self, idempotency_key: str, prepared: PreparedRainIssuance
    ) -> PreparedRainIssuance:
        async with self._sessions() as session, session.begin():
            return await SqlPreparedRainIssuanceStore(session, self._secret).persist_first(
                idempotency_key, prepared
            )


class InMemoryPreparedRainIssuanceStore:
    """Explicit test-only store used by transport-level adapter tests."""

    def __init__(self) -> None:
        self._prepared: dict[str, PreparedRainIssuance] = {}

    async def load(self, idempotency_key: str) -> PreparedRainIssuance | None:
        return self._prepared.get(idempotency_key)

    async def persist_first(
        self, idempotency_key: str, prepared: PreparedRainIssuance
    ) -> PreparedRainIssuance:
        return self._prepared.setdefault(idempotency_key, prepared)


__all__ = [
    "InMemoryPreparedRainIssuanceStore",
    "PreparedRainIssuance",
    "PreparedRainIssuanceStore",
    "SessionScopedPreparedRainIssuanceStore",
    "SqlPreparedRainIssuanceStore",
]
