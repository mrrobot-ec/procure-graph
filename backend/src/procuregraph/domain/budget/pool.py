"""BudgetPool aggregate root: every money movement returns a balanced JournalEntry."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from procuregraph.domain.budget.account import Account, AccountKind, PoolAccounts
from procuregraph.domain.budget.errors import (
    InsufficientFundsError,
    InvalidAccountError,
    InvalidTransferError,
    NonPositiveAmountError,
)
from procuregraph.domain.budget.journal import EntryDirection, JournalEntry, JournalLine
from procuregraph.domain.budget.postings import JournalReason
from procuregraph.domain.shared.id_generator import IdGenerator
from procuregraph.domain.shared.ids import AccountId, MissionId, PaymentId, PoolId
from procuregraph.domain.shared.money import USD, Money


class PoolKind(StrEnum):
    BENCHMARK = "benchmark"
    PURCHASE = "purchase"
    CONTINGENCY = "contingency"


_Leg = tuple[AccountId, AccountKind]
_Legs = tuple[_Leg, _Leg]


@dataclass
class BudgetPool:
    """The transactional money boundary of a mission.

    Invariant: balances only move via balanced journal entries; available,
    reserved, and spent balances never go negative.
    """

    id: PoolId
    mission_id: MissionId
    kind: PoolKind
    key: str
    currency: str
    accounts: PoolAccounts
    parent_id: PoolId | None = None
    allocated: Money = field(init=False)
    available_balance: Money = field(init=False)
    reserved_balance: Money = field(init=False)
    spent_balance: Money = field(init=False)

    def __post_init__(self) -> None:
        for account in (self.accounts.available, self.accounts.reserved, self.accounts.spent):
            if account.mission_id != self.mission_id:
                raise InvalidAccountError(f"account {account.id} belongs to another mission")
            if account.pool_id != self.id:
                raise InvalidAccountError(f"account {account.id} belongs to another pool")
            if account.currency != self.currency:
                raise InvalidAccountError(f"account {account.id} uses another currency")
        zero = Money.zero(self.currency)
        self.allocated = zero
        self.available_balance = zero
        self.reserved_balance = zero
        self.spent_balance = zero

    @classmethod
    def open(
        cls,
        ids: IdGenerator,
        mission_id: MissionId,
        kind: PoolKind,
        key: str | None = None,
        currency: str = USD,
    ) -> BudgetPool:
        """Create a pool with freshly-identified available/reserved/spent accounts."""
        pool_id = PoolId(ids.new_id())
        accounts = PoolAccounts(
            available=_account(ids, mission_id, pool_id, AccountKind.AVAILABLE, currency),
            reserved=_account(ids, mission_id, pool_id, AccountKind.RESERVED, currency),
            spent=_account(ids, mission_id, pool_id, AccountKind.SPENT, currency),
        )
        return cls(
            id=pool_id,
            mission_id=mission_id,
            kind=kind,
            key=key if key is not None else kind.value,
            currency=currency,
            accounts=accounts,
        )

    def allocate(self, funding_account: Account, amount: Money, key: str) -> JournalEntry:
        """Fund this pool from the mission funding account (allocate journal)."""
        _require_positive(amount)
        if funding_account.kind is not AccountKind.FUNDING:
            raise InvalidAccountError(
                f"allocate requires a funding account, got {funding_account.kind}"
            )
        if funding_account.mission_id != self.mission_id:
            raise InvalidAccountError(
                f"funding account {funding_account.id} belongs to another mission"
            )
        new_allocated = self.allocated + amount
        new_available = self.available_balance + amount
        entry = self._entry(
            JournalReason.ALLOCATE,
            key,
            amount,
            (
                (funding_account.id, AccountKind.FUNDING),
                (self.accounts.available.id, AccountKind.AVAILABLE),
            ),
        )
        self.allocated = new_allocated
        self.available_balance = new_available
        return entry

    def reserve(self, amount: Money, key: str, proposal_id: PaymentId) -> JournalEntry:
        """Move available → reserved for an allowed proposal (reserve journal)."""
        _require_positive(amount)
        if amount > self.available_balance:
            raise InsufficientFundsError(
                self.key, amount.amount_minor, self.available_balance.amount_minor
            )
        new_available = self.available_balance - amount
        new_reserved = self.reserved_balance + amount
        entry = self._entry(
            JournalReason.RESERVE,
            key,
            amount,
            (
                (self.accounts.available.id, AccountKind.AVAILABLE),
                (self.accounts.reserved.id, AccountKind.RESERVED),
            ),
            proposal_id=proposal_id,
        )
        self.available_balance = new_available
        self.reserved_balance = new_reserved
        return entry

    def commit(self, amount: Money, key: str, proposal_id: PaymentId) -> JournalEntry:
        """Move reserved → spent on confirmed settlement (commit journal)."""
        _require_positive(amount)
        if amount > self.reserved_balance:
            raise InsufficientFundsError(
                self.key, amount.amount_minor, self.reserved_balance.amount_minor
            )
        new_reserved = self.reserved_balance - amount
        new_spent = self.spent_balance + amount
        entry = self._entry(
            JournalReason.COMMIT,
            key,
            amount,
            (
                (self.accounts.reserved.id, AccountKind.RESERVED),
                (self.accounts.spent.id, AccountKind.SPENT),
            ),
            proposal_id=proposal_id,
        )
        self.reserved_balance = new_reserved
        self.spent_balance = new_spent
        return entry

    def release(self, amount: Money, key: str, proposal_id: PaymentId) -> JournalEntry:
        """Move reserved → available on proven failure (release journal)."""
        _require_positive(amount)
        if amount > self.reserved_balance:
            raise InsufficientFundsError(
                self.key, amount.amount_minor, self.reserved_balance.amount_minor
            )
        new_reserved = self.reserved_balance - amount
        new_available = self.available_balance + amount
        entry = self._entry(
            JournalReason.RELEASE,
            key,
            amount,
            (
                (self.accounts.reserved.id, AccountKind.RESERVED),
                (self.accounts.available.id, AccountKind.AVAILABLE),
            ),
            proposal_id=proposal_id,
        )
        self.reserved_balance = new_reserved
        self.available_balance = new_available
        return entry

    def transfer_from_contingency(
        self, source: BudgetPool, amount: Money, key: str
    ) -> JournalEntry:
        """Top this pool up from the mission's contingency pool (transfer journal).

        Moves the journalized allocation together with the available balance so
        allocated == available + reserved + spent keeps holding on both pools.
        """
        _require_positive(amount)
        if source is self:
            raise InvalidTransferError("cannot transfer a pool into itself")
        if source.kind is not PoolKind.CONTINGENCY:
            raise InvalidTransferError("transfers may only draw from the contingency pool")
        if source.mission_id != self.mission_id:
            raise InvalidTransferError("cannot transfer across missions")
        if amount > source.available_balance:
            raise InsufficientFundsError(
                source.key, amount.amount_minor, source.available_balance.amount_minor
            )
        new_source_allocated = source.allocated - amount
        new_source_available = source.available_balance - amount
        new_target_allocated = self.allocated + amount
        new_target_available = self.available_balance + amount
        entry = self._entry(
            JournalReason.TRANSFER,
            key,
            amount,
            (
                (source.accounts.available.id, AccountKind.AVAILABLE),
                (self.accounts.available.id, AccountKind.AVAILABLE),
            ),
        )
        source.allocated = new_source_allocated
        source.available_balance = new_source_available
        self.allocated = new_target_allocated
        self.available_balance = new_target_available
        return entry

    def _entry(
        self,
        reason: JournalReason,
        key: str,
        amount: Money,
        legs: _Legs,
        proposal_id: PaymentId | None = None,
    ) -> JournalEntry:
        (debit_id, debit_kind), (credit_id, credit_kind) = legs
        return JournalEntry(
            reason=reason,
            idempotency_key=key,
            mission_id=self.mission_id,
            currency=self.currency,
            lines=(
                JournalLine(debit_id, debit_kind, EntryDirection.DEBIT, amount),
                JournalLine(credit_id, credit_kind, EntryDirection.CREDIT, amount),
            ),
            proposal_id=proposal_id,
        )


def _require_positive(amount: Money) -> None:
    if not amount.is_positive:
        raise NonPositiveAmountError(amount.amount_minor)


def _account(
    ids: IdGenerator,
    mission_id: MissionId,
    pool_id: PoolId,
    kind: AccountKind,
    currency: str,
) -> Account:
    return Account(AccountId(ids.new_id()), mission_id, pool_id, kind, currency)
