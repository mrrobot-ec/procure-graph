"""Intent-oriented SQL repository for journal-backed budget pools."""

from __future__ import annotations

from collections.abc import Mapping
from typing import cast
from uuid import UUID

from sqlalchemy import case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from procuregraph.domain.budget.account import Account
from procuregraph.domain.budget.journal import JournalEntry
from procuregraph.domain.budget.pool import BudgetPool
from procuregraph.domain.shared.ids import MissionId, PoolId
from procuregraph.infrastructure.db import pool_converter
from procuregraph.infrastructure.db.lock_order import ordered_account_ids
from procuregraph.infrastructure.db.tables import accounts, budget_pools, journal_lines, journals


class SqlPoolsRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, pool: BudgetPool) -> None:
        pool_row, account_rows = pool_converter.from_domain(pool)
        await self._session.execute(budget_pools.insert().values(**pool_row))
        await self._session.execute(accounts.insert(), list(account_rows))

    async def add_funding_account(self, account: Account) -> None:
        await self._session.execute(
            accounts.insert().values(**pool_converter.account_from_domain(account))
        )

    async def funding_account(self, mission_id: MissionId) -> Account:
        row = (
            (
                await self._session.execute(
                    select(accounts).where(
                        accounts.c.mission_id == mission_id, accounts.c.kind == "funding"
                    )
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise KeyError(mission_id)
        return pool_converter.account_to_domain(row)

    async def get_for_update(self, pool_id: PoolId) -> BudgetPool:
        row = (
            (
                await self._session.execute(
                    select(budget_pools).where(budget_pools.c.id == pool_id).with_for_update()
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise KeyError(pool_id)
        await self._lock_accounts(cast(MissionId, row["mission_id"]), pool_id)
        return await self._hydrate(row)

    async def with_accounts_locked(self, mission_id: MissionId) -> tuple[BudgetPool, ...]:
        pool_rows = (
            (
                await self._session.execute(
                    select(budget_pools)
                    .where(budget_pools.c.mission_id == mission_id)
                    .order_by(budget_pools.c.id)
                )
            )
            .mappings()
            .all()
        )
        ids = (
            (
                await self._session.execute(
                    select(accounts.c.id).where(
                        accounts.c.mission_id == mission_id, accounts.c.pool_id.is_not(None)
                    )
                )
            )
            .scalars()
            .all()
        )
        ordered = ordered_account_ids(ids)
        if ordered:
            await self._session.execute(
                select(accounts.c.id)
                .where(accounts.c.id.in_(ordered))
                .order_by(accounts.c.id)
                .with_for_update()
            )
        return tuple([await self._hydrate(row) for row in pool_rows])

    async def record_journal(self, entry: JournalEntry) -> None:
        """Append one balanced journal, preserving idempotent replay semantics."""
        try:
            async with self._session.begin_nested():
                journal_id = (
                    await self._session.execute(
                        journals.insert()
                        .values(
                            mission_id=entry.mission_id,
                            reason=entry.reason.value,
                            proposal_id=entry.proposal_id,
                            idempotency_key=entry.idempotency_key,
                            currency=entry.currency,
                        )
                        .returning(journals.c.id)
                    )
                ).scalar_one()
                await self._session.execute(
                    journal_lines.insert(),
                    [
                        {
                            "journal_id": journal_id,
                            "line_no": line_no,
                            "account_id": line.account_id,
                            "direction": line.direction.value,
                            "amount_minor": line.amount.amount_minor,
                        }
                        for line_no, line in enumerate(entry.lines, start=1)
                    ],
                )
        except IntegrityError as error:
            if not _is_idempotency_replay(error):
                raise

    async def _lock_accounts(self, mission_id: MissionId, pool_id: PoolId) -> None:
        ids = (
            (
                await self._session.execute(
                    select(accounts.c.id).where(
                        accounts.c.mission_id == mission_id, accounts.c.pool_id == pool_id
                    )
                )
            )
            .scalars()
            .all()
        )
        ordered = ordered_account_ids(ids)
        await self._session.execute(
            select(accounts.c.id)
            .where(accounts.c.id.in_(ordered))
            .order_by(accounts.c.id)
            .with_for_update()
        )

    async def _hydrate(self, pool_row: object) -> BudgetPool:
        row = cast(Mapping[str, object], pool_row)
        pool_id = cast(UUID, row["id"])
        account_rows = (
            (await self._session.execute(select(accounts).where(accounts.c.pool_id == pool_id)))
            .mappings()
            .all()
        )
        balance_rows = (
            await self._session.execute(
                select(
                    accounts.c.id,
                    func.coalesce(
                        func.sum(
                            case(
                                (
                                    journal_lines.c.direction == "credit",
                                    journal_lines.c.amount_minor,
                                ),
                                else_=-journal_lines.c.amount_minor,
                            )
                        ),
                        0,
                    ).label("balance"),
                )
                .outerjoin(journal_lines, journal_lines.c.account_id == accounts.c.id)
                .where(accounts.c.pool_id == pool_id)
                .group_by(accounts.c.id)
            )
        ).all()
        balances: dict[UUID, int] = {
            cast(UUID, balance_row[0]): int(balance_row[1]) for balance_row in balance_rows
        }
        return pool_converter.to_domain(row, account_rows, balances)


def _is_idempotency_replay(error: IntegrityError) -> bool:
    diagnostic = getattr(error.orig, "diag", None)
    return (
        getattr(error.orig, "sqlstate", None) == "23505"
        and getattr(diagnostic, "constraint_name", None) == "journals_idempotency_key_key"
    )


__all__ = ["SqlPoolsRepository"]
