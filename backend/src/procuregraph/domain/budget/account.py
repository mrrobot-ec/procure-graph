"""Account entity and AccountKind: the ledgerable balance buckets of a mission."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from procuregraph.domain.budget.errors import InvalidAccountError
from procuregraph.domain.shared.ids import AccountId, MissionId, PoolId


class AccountKind(StrEnum):
    FUNDING = "funding"
    AVAILABLE = "available"
    RESERVED = "reserved"
    SPENT = "spent"


@dataclass(eq=False)
class Account:
    """A single balance bucket; funding accounts are mission-level (no pool).

    Invariant: kind == funding if and only if the account has no pool.
    """

    id: AccountId
    mission_id: MissionId
    pool_id: PoolId | None
    kind: AccountKind
    currency: str

    def __post_init__(self) -> None:
        if (self.kind is AccountKind.FUNDING) != (self.pool_id is None):
            raise InvalidAccountError(
                f"account kind {self.kind} is incompatible with pool_id {self.pool_id}"
            )

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Account):
            return NotImplemented
        return self.id == other.id

    def __hash__(self) -> int:
        return hash(self.id)


@dataclass(frozen=True)
class PoolAccounts:
    """The three per-pool accounts a BudgetPool posts against."""

    available: Account
    reserved: Account
    spent: Account

    def __post_init__(self) -> None:
        expected = (
            (self.available, AccountKind.AVAILABLE),
            (self.reserved, AccountKind.RESERVED),
            (self.spent, AccountKind.SPENT),
        )
        for account, kind in expected:
            if account.kind is not kind:
                raise InvalidAccountError(f"expected a {kind} account, got {account.kind}")
