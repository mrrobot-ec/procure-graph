"""Anti-corruption conversion for budget pools, accounts, and balances."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import cast
from uuid import UUID

from procuregraph.domain.budget.account import Account, AccountKind, PoolAccounts
from procuregraph.domain.budget.pool import BudgetPool, PoolKind
from procuregraph.domain.shared.ids import AccountId, MissionId, PoolId
from procuregraph.domain.shared.money import Money
from procuregraph.infrastructure.db.row_types import PersistenceRow


def account_from_domain(account: Account) -> dict[str, object]:
    return {
        "id": account.id,
        "mission_id": account.mission_id,
        "pool_id": account.pool_id,
        "kind": account.kind.value,
        "currency": account.currency,
    }


def account_to_domain(row: PersistenceRow) -> Account:
    pool_value = cast(UUID | None, row["pool_id"])
    return Account(
        id=AccountId(cast(UUID, row["id"])),
        mission_id=MissionId(cast(UUID, row["mission_id"])),
        pool_id=PoolId(pool_value) if pool_value is not None else None,
        kind=AccountKind(cast(str, row["kind"])),
        currency=cast(str, row["currency"]),
    )


def from_domain(pool: BudgetPool) -> tuple[dict[str, object], tuple[dict[str, object], ...]]:
    row = {
        "id": pool.id,
        "mission_id": pool.mission_id,
        "pool_key": pool.key,
        "kind": pool.kind.value,
        "parent_id": pool.parent_id,
        "allocated_minor": pool.allocated.amount_minor,
        "currency": pool.currency,
    }
    account_rows = tuple(
        account_from_domain(account)
        for account in (pool.accounts.available, pool.accounts.reserved, pool.accounts.spent)
    )
    return row, account_rows


def to_domain(
    row: PersistenceRow,
    account_rows: Sequence[PersistenceRow],
    balances: Mapping[UUID, int],
) -> BudgetPool:
    by_kind = {account.kind: account for account in map(account_to_domain, account_rows)}
    pool = BudgetPool(
        id=PoolId(cast(UUID, row["id"])),
        mission_id=MissionId(cast(UUID, row["mission_id"])),
        kind=PoolKind(cast(str, row["kind"])),
        key=cast(str, row["pool_key"]),
        currency=cast(str, row["currency"]),
        accounts=PoolAccounts(
            available=by_kind[AccountKind.AVAILABLE],
            reserved=by_kind[AccountKind.RESERVED],
            spent=by_kind[AccountKind.SPENT],
        ),
        parent_id=(
            PoolId(cast(UUID, row["parent_id"])) if row.get("parent_id") is not None else None
        ),
    )
    pool.available_balance = Money(
        balances.get(UUID(str(pool.accounts.available.id)), 0), pool.currency
    )
    pool.reserved_balance = Money(
        balances.get(UUID(str(pool.accounts.reserved.id)), 0), pool.currency
    )
    pool.spent_balance = Money(balances.get(UUID(str(pool.accounts.spent.id)), 0), pool.currency)
    pool.allocated = pool.available_balance + pool.reserved_balance + pool.spent_balance
    return pool


__all__ = ["account_from_domain", "account_to_domain", "from_domain", "to_domain"]
