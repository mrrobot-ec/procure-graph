"""Intent-oriented SQL repository for reconciliation cases."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from procuregraph.application.ports.records import ReconciliationCase
from procuregraph.domain.shared.ids import AttemptId
from procuregraph.infrastructure.db import reconciliation_case_converter
from procuregraph.infrastructure.db.tables import reconciliation_cases


class SqlReconciliationCasesRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def open(self, case: ReconciliationCase) -> None:
        await self._session.execute(
            reconciliation_cases.insert().values(**reconciliation_case_converter.from_domain(case))
        )

    async def for_attempt(self, attempt_id: AttemptId) -> ReconciliationCase | None:
        row = (
            (
                await self._session.execute(
                    select(reconciliation_cases).where(
                        reconciliation_cases.c.attempt_id == attempt_id
                    )
                )
            )
            .mappings()
            .one_or_none()
        )
        return reconciliation_case_converter.to_domain(row) if row is not None else None


__all__ = ["SqlReconciliationCasesRepository"]
