"""Intent-oriented SQL repository for payment attempts."""

from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from procuregraph.domain.payment.attempt import PaymentAttempt
from procuregraph.domain.shared.ids import AttemptId
from procuregraph.infrastructure.db import attempt_converter
from procuregraph.infrastructure.db.tables import payment_attempts


class SqlAttemptsRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._tracked: dict[AttemptId, PaymentAttempt] = {}

    async def add(self, attempt: PaymentAttempt) -> None:
        await self._session.execute(
            payment_attempts.insert().values(**attempt_converter.from_domain(attempt))
        )

    async def get(self, attempt_id: AttemptId) -> PaymentAttempt:
        row = (
            (
                await self._session.execute(
                    select(payment_attempts).where(payment_attempts.c.id == attempt_id)
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise KeyError(attempt_id)
        return attempt_converter.to_domain(row)

    async def get_for_update(self, attempt_id: AttemptId) -> PaymentAttempt:
        row = (
            (
                await self._session.execute(
                    select(payment_attempts)
                    .where(payment_attempts.c.id == attempt_id)
                    .with_for_update()
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise KeyError(attempt_id)
        attempt = attempt_converter.to_domain(row)
        self._tracked[attempt_id] = attempt
        return attempt

    async def by_idempotency_key(self, key: str) -> PaymentAttempt | None:
        row = (
            (
                await self._session.execute(
                    select(payment_attempts).where(payment_attempts.c.idempotency_key == key)
                )
            )
            .mappings()
            .one_or_none()
        )
        return attempt_converter.to_domain(row) if row is not None else None

    async def flush(self) -> None:
        for attempt in self._tracked.values():
            await self._session.execute(
                update(payment_attempts)
                .where(payment_attempts.c.id == attempt.id)
                .values(status=attempt.status.value, rail_ref=attempt.rail_ref)
            )


__all__ = ["SqlAttemptsRepository"]
