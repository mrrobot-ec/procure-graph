from typing import Protocol

from procuregraph.domain.budget.account import Account
from procuregraph.domain.budget.journal import JournalEntry
from procuregraph.domain.budget.pool import BudgetPool
from procuregraph.domain.shared.ids import MissionId, PoolId


class PoolsRepository(Protocol):
    async def add(self, pool: BudgetPool) -> None: ...

    async def add_funding_account(self, account: Account) -> None: ...

    async def funding_account(self, mission_id: MissionId) -> Account: ...

    async def get_for_update(self, pool_id: PoolId) -> BudgetPool: ...

    async def with_accounts_locked(self, mission_id: MissionId) -> tuple[BudgetPool, ...]: ...

    async def record_journal(self, entry: JournalEntry) -> None: ...
