"""Intent-oriented SQL repository for claim-then-act rail operations."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from procuregraph.application.ports.records import RailOperation, RailOperationType
from procuregraph.domain.payment.rail import Rail
from procuregraph.infrastructure.db import rail_operation_converter
from procuregraph.infrastructure.db.tables import rail_operations


class SqlRailOperationsRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, operation: RailOperation) -> None:
        await self._session.execute(
            rail_operations.insert().values(**rail_operation_converter.from_domain(operation))
        )

    async def by_key(
        self, rail: Rail, operation_type: RailOperationType, idempotency_key: str
    ) -> RailOperation | None:
        rail_value = "rain" if rail is Rail.RAIN_CARD else rail.value
        row = (
            (
                await self._session.execute(
                    select(rail_operations).where(
                        rail_operations.c.rail == rail_value,
                        rail_operations.c.operation_type == operation_type.value,
                        rail_operations.c.idempotency_key == idempotency_key,
                    )
                )
            )
            .mappings()
            .one_or_none()
        )
        return rail_operation_converter.to_domain(row) if row is not None else None

    async def by_id(self, operation_id: UUID) -> RailOperation | None:
        row = (
            (
                await self._session.execute(
                    select(rail_operations).where(rail_operations.c.id == operation_id)
                )
            )
            .mappings()
            .one_or_none()
        )
        return rail_operation_converter.to_domain(row) if row is not None else None

    async def try_take_over(
        self, operation_id: UUID, owner: UUID, lease_expires_at: datetime
    ) -> bool:
        claimed = await self._session.execute(
            update(rail_operations)
            .where(
                rail_operations.c.id == operation_id,
                rail_operations.c.status.in_(("in_progress", "prepared", "unknown")),
                or_(
                    rail_operations.c.owner == owner,
                    rail_operations.c.lease_expires_at.is_(None),
                    rail_operations.c.lease_expires_at <= func.now(),
                ),
            )
            .values(owner=owner, lease_expires_at=lease_expires_at)
            .returning(rail_operations.c.id)
        )
        return claimed.scalar_one_or_none() is not None

    async def claim_unfinished(
        self, owner: UUID, lease_expires_at: datetime, limit: int
    ) -> tuple[RailOperation, ...]:
        candidates = (
            select(rail_operations.c.id)
            .where(
                rail_operations.c.operation_type.in_(
                    (
                        "submit_payment",
                        "freeze_card",
                        "retire_card",
                        "reverse_payment",
                        "refund_payment",
                    )
                ),
                rail_operations.c.status.in_(("in_progress", "prepared", "unknown")),
                or_(
                    rail_operations.c.lease_expires_at.is_(None),
                    rail_operations.c.lease_expires_at <= func.now(),
                ),
            )
            .order_by(rail_operations.c.submitted_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
            .cte("rail_operation_candidates")
        )
        rows = (
            (
                await self._session.execute(
                    update(rail_operations)
                    .where(rail_operations.c.id == candidates.c.id)
                    .values(owner=owner, lease_expires_at=lease_expires_at)
                    .returning(rail_operations)
                )
            )
            .mappings()
            .all()
        )
        return tuple(rail_operation_converter.to_domain(row) for row in rows)

    async def complete(
        self,
        operation_id: UUID,
        external_ref: str | None,
        response_redacted: Mapping[str, object] | None = None,
    ) -> None:
        await self._session.execute(
            update(rail_operations)
            .where(rail_operations.c.id == operation_id)
            .values(
                status="succeeded",
                external_ref=external_ref,
                response_redacted=(
                    dict(response_redacted) if response_redacted is not None else None
                ),
                lease_expires_at=None,
                confirmed_at=func.now(),
            )
        )

    async def fail(self, operation_id: UUID, failure_class: str) -> None:
        await self._session.execute(
            update(rail_operations)
            .where(rail_operations.c.id == operation_id)
            .values(status="failed", failure_class=failure_class, lease_expires_at=None)
        )

    async def mark_unknown(self, operation_id: UUID, failure_class: str) -> None:
        await self._session.execute(
            update(rail_operations)
            .where(rail_operations.c.id == operation_id)
            .values(status="unknown", failure_class=failure_class, lease_expires_at=None)
        )


__all__ = ["SqlRailOperationsRepository"]
