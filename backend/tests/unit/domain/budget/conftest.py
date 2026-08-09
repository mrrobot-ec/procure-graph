"""Shared builders for budget-domain tests."""

from uuid import UUID

import pytest

from procuregraph.domain.budget.account import Account, AccountKind
from procuregraph.domain.budget.pool import BudgetPool, PoolKind
from procuregraph.domain.shared.ids import AccountId, MissionId

MISSION = MissionId(UUID("00000000-0000-0000-0000-0000000000a1"))
OTHER_MISSION = MissionId(UUID("00000000-0000-0000-0000-0000000000a2"))


class SequentialIds:
    """Deterministic IdGenerator for tests."""

    def __init__(self, start: int = 0) -> None:
        self._next = start

    def new_id(self) -> UUID:
        self._next += 1
        return UUID(int=self._next)


def funding_account(mission: MissionId = MISSION, currency: str = "USD") -> Account:
    return Account(AccountId(UUID(int=0xF0)), mission, None, AccountKind.FUNDING, currency)


@pytest.fixture
def ids() -> SequentialIds:
    return SequentialIds()


@pytest.fixture
def pool(ids: SequentialIds) -> BudgetPool:
    return BudgetPool.open(ids, MISSION, PoolKind.PURCHASE)
