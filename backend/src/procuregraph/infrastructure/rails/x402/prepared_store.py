"""Durable PreparedPayloadStore over `rail_operations.prepared_payload`.

First writer wins: the signed bytes are sealed and written with
`UPDATE … WHERE prepared_payload IS NULL`, so a concurrent or resumed attempt
reads back the FIRST payload and re-sends it byte-identically instead of
signing again (design/02 §7; round-10 item 1).

The row is located by the operation's durable idempotency key, which is the
same key `execute_payment` / `run_audition` pass to the rail.
"""

from __future__ import annotations

import json
from typing import cast

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from procuregraph.infrastructure.db.tables import rail_operations
from procuregraph.infrastructure.rails.x402.crypto import seal, unseal
from procuregraph.infrastructure.rails.x402.payload import PreparedPayload


def _encode(prepared: PreparedPayload) -> bytes:
    return json.dumps(
        {
            "payment_id": prepared.payment_id,
            "request_digest": prepared.request_digest,
            "signature_header": prepared.signature_header.decode("ascii"),
            "amount_minor": prepared.amount_minor,
            "settlement_tx_hash": prepared.settlement_tx_hash,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def _decode(raw: bytes) -> PreparedPayload:
    decoded = cast("dict[str, object]", json.loads(raw.decode("utf-8")))
    return PreparedPayload(
        payment_id=cast("str", decoded["payment_id"]),
        request_digest=cast("str", decoded["request_digest"]),
        signature_header=cast("str", decoded["signature_header"]).encode("ascii"),
        amount_minor=cast("int", decoded["amount_minor"]),
        settlement_tx_hash=cast("str | None", decoded["settlement_tx_hash"]),
    )


class SqlPreparedPayloadStore:
    """Persists signed bytes on the claimed rail operation before any send."""

    def __init__(self, session: AsyncSession, secret: bytes) -> None:
        self._session = session
        self._secret = secret

    async def load(self, idempotency_key: str) -> PreparedPayload | None:
        """Return the canonical payload for a claimed operation, if one exists."""
        sealed = await self._sealed(idempotency_key)
        return _decode(unseal(self._secret, sealed)) if sealed is not None else None

    async def persist_first(
        self, idempotency_key: str, prepared: PreparedPayload
    ) -> PreparedPayload:
        """Write once; a later writer reads back the first payload verbatim."""
        await self._session.execute(
            update(rail_operations)
            .where(
                rail_operations.c.idempotency_key == idempotency_key,
                rail_operations.c.prepared_payload.is_(None),
            )
            .values(status="prepared", prepared_payload=seal(self._secret, _encode(prepared)))
        )
        canonical = await self.load(idempotency_key)
        return canonical if canonical is not None else prepared

    async def record_settlement(self, idempotency_key: str, tx_hash: str) -> None:
        """Attach settlement evidence without disturbing the signed bytes."""
        current = await self.load(idempotency_key)
        if current is None:
            return
        settled = PreparedPayload(
            payment_id=current.payment_id,
            request_digest=current.request_digest,
            signature_header=current.signature_header,
            amount_minor=current.amount_minor,
            settlement_tx_hash=tx_hash,
        )
        await self._session.execute(
            update(rail_operations)
            .where(rail_operations.c.idempotency_key == idempotency_key)
            .values(prepared_payload=seal(self._secret, _encode(settled)))
        )

    async def _sealed(self, idempotency_key: str) -> bytes | None:
        row = (
            (
                await self._session.execute(
                    select(rail_operations.c.prepared_payload).where(
                        rail_operations.c.idempotency_key == idempotency_key
                    )
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            return None
        return cast("bytes | None", row["prepared_payload"])


class SessionScopedPreparedPayloadStore:
    """The same store, but opening (and committing) its own short transaction.

    `SqlPreparedPayloadStore` deliberately takes a live session so it can join a
    caller's transaction. The payment engine outlives any one transaction, so
    the composition root binds THIS wrapper instead: each claim/settlement write
    commits on its own, which is what "persist the signed bytes BEFORE the send"
    requires — bytes that vanish with an outer rollback are not a claim.
    """

    def __init__(self, sessions: async_sessionmaker[AsyncSession], secret: bytes) -> None:
        self._sessions = sessions
        self._secret = secret

    async def load(self, idempotency_key: str) -> PreparedPayload | None:
        """Read the canonical payload in its own read-only session."""
        async with self._sessions() as session:
            return await SqlPreparedPayloadStore(session, self._secret).load(idempotency_key)

    async def persist_first(
        self, idempotency_key: str, prepared: PreparedPayload
    ) -> PreparedPayload:
        """Commit the signed bytes on their own before any send is attempted."""
        async with self._sessions() as session, session.begin():
            return await SqlPreparedPayloadStore(session, self._secret).persist_first(
                idempotency_key, prepared
            )

    async def record_settlement(self, idempotency_key: str, tx_hash: str) -> None:
        """Attach settlement evidence in its own transaction."""
        async with self._sessions() as session, session.begin():
            await SqlPreparedPayloadStore(session, self._secret).record_settlement(
                idempotency_key, tx_hash
            )


__all__ = ["SessionScopedPreparedPayloadStore", "SqlPreparedPayloadStore"]
