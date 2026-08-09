"""BudgetPool aggregate: every movement returns a balanced journal, balances never go negative."""

from uuid import UUID

import pytest
from hypothesis import given
from hypothesis import strategies as st

from procuregraph.domain.budget.account import Account, AccountKind, PoolAccounts
from procuregraph.domain.budget.errors import (
    InsufficientFundsError,
    InvalidAccountError,
    InvalidTransferError,
    NonPositiveAmountError,
)
from procuregraph.domain.budget.journal import EntryDirection, JournalEntry
from procuregraph.domain.budget.pool import BudgetPool, PoolKind
from procuregraph.domain.shared.errors import CurrencyMismatchError
from procuregraph.domain.shared.ids import AccountId, PaymentId, PoolId
from procuregraph.domain.shared.money import Money
from tests.unit.domain.budget.conftest import (
    MISSION,
    OTHER_MISSION,
    SequentialIds,
    funding_account,
)

PROPOSAL = PaymentId(UUID(int=0x77))


def usd(amount: int) -> Money:
    return Money(amount, "USD")


def funded_pool(ids: SequentialIds, amount: int = 1800) -> BudgetPool:
    pool = BudgetPool.open(ids, MISSION, PoolKind.PURCHASE)
    pool.allocate(funding_account(), usd(amount), "fund")
    return pool


def net_on_account(entries: list[JournalEntry], account_id: AccountId) -> int:
    total = 0
    for entry in entries:
        for leg in entry.lines:
            if leg.account_id == account_id:
                sign = 1 if leg.direction is EntryDirection.CREDIT else -1
                total += sign * leg.amount.amount_minor
    return total


class TestOpen:
    def test_open_wires_three_accounts_to_the_pool(self, ids: SequentialIds) -> None:
        pool = BudgetPool.open(ids, MISSION, PoolKind.BENCHMARK)
        assert pool.key == "benchmark"
        assert pool.currency == "USD"
        for account, kind in (
            (pool.accounts.available, AccountKind.AVAILABLE),
            (pool.accounts.reserved, AccountKind.RESERVED),
            (pool.accounts.spent, AccountKind.SPENT),
        ):
            assert account.kind is kind
            assert account.pool_id == pool.id
            assert account.mission_id == MISSION

    def test_open_accepts_an_explicit_key(self, ids: SequentialIds) -> None:
        assert BudgetPool.open(ids, MISSION, PoolKind.PURCHASE, key="p2").key == "p2"

    def test_balances_start_at_zero(self, pool: BudgetPool) -> None:
        assert pool.allocated == usd(0)
        assert pool.available_balance == usd(0)
        assert pool.reserved_balance == usd(0)
        assert pool.spent_balance == usd(0)

    def test_kinds_are_lowercase_strings(self) -> None:
        assert [k.value for k in PoolKind] == ["benchmark", "purchase", "contingency"]


class TestAccountWiring:
    def wrong_account(self, pool: BudgetPool, **overrides: object) -> PoolAccounts:
        fields = {
            "mission_id": MISSION,
            "pool_id": pool.id,
            "currency": "USD",
        } | overrides
        return PoolAccounts(
            available=Account(
                AccountId(UUID(int=901)),
                fields["mission_id"],  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
                fields["pool_id"],  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
                AccountKind.AVAILABLE,
                fields["currency"],  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
            ),
            reserved=pool.accounts.reserved,
            spent=pool.accounts.spent,
        )

    def test_account_of_another_mission_is_rejected(self, pool: BudgetPool) -> None:
        with pytest.raises(InvalidAccountError):
            BudgetPool(
                id=pool.id,
                mission_id=MISSION,
                kind=PoolKind.PURCHASE,
                key="purchase",
                currency="USD",
                accounts=self.wrong_account(pool, mission_id=OTHER_MISSION),
            )

    def test_account_of_another_pool_is_rejected(self, pool: BudgetPool) -> None:
        with pytest.raises(InvalidAccountError):
            BudgetPool(
                id=pool.id,
                mission_id=MISSION,
                kind=PoolKind.PURCHASE,
                key="purchase",
                currency="USD",
                accounts=self.wrong_account(pool, pool_id=PoolId(UUID(int=999))),
            )

    def test_account_of_another_currency_is_rejected(self, pool: BudgetPool) -> None:
        with pytest.raises(InvalidAccountError):
            BudgetPool(
                id=pool.id,
                mission_id=MISSION,
                kind=PoolKind.PURCHASE,
                key="purchase",
                currency="USD",
                accounts=self.wrong_account(pool, currency="EUR"),
            )


class TestAllocate:
    def test_allocate_funds_the_pool_via_a_funding_debit(self, pool: BudgetPool) -> None:
        entry = pool.allocate(funding_account(), usd(1800), "fund-1")
        assert pool.allocated == usd(1800)
        assert pool.available_balance == usd(1800)
        debit, credit = entry.lines
        assert debit.account_kind is AccountKind.FUNDING
        assert debit.direction is EntryDirection.DEBIT
        assert credit.account_id == pool.accounts.available.id
        assert entry.idempotency_key == "fund-1"
        assert entry.proposal_id is None

    def test_non_positive_amount_is_rejected(self, pool: BudgetPool) -> None:
        with pytest.raises(NonPositiveAmountError):
            pool.allocate(funding_account(), usd(0), "fund")

    def test_non_funding_account_is_rejected(self, pool: BudgetPool) -> None:
        with pytest.raises(InvalidAccountError):
            pool.allocate(pool.accounts.available, usd(100), "fund")

    def test_funding_account_of_another_mission_is_rejected(self, pool: BudgetPool) -> None:
        with pytest.raises(InvalidAccountError):
            pool.allocate(funding_account(mission=OTHER_MISSION), usd(100), "fund")

    def test_cross_currency_allocation_is_refused(self, pool: BudgetPool) -> None:
        with pytest.raises(CurrencyMismatchError):
            pool.allocate(funding_account(), Money(100, "EUR"), "fund")
        assert pool.allocated == usd(0)


class TestReserve:
    def test_reserve_moves_available_to_reserved(self, ids: SequentialIds) -> None:
        pool = funded_pool(ids)
        entry = pool.reserve(usd(1200), "res-1", PROPOSAL)
        assert pool.available_balance == usd(600)
        assert pool.reserved_balance == usd(1200)
        assert entry.proposal_id == PROPOSAL
        assert entry.lines[0].account_id == pool.accounts.available.id
        assert entry.lines[1].account_id == pool.accounts.reserved.id

    def test_reserve_beyond_available_is_refused(self, ids: SequentialIds) -> None:
        pool = funded_pool(ids, amount=100)
        with pytest.raises(InsufficientFundsError) as exc:
            pool.reserve(usd(101), "res-1", PROPOSAL)
        assert exc.value.pool_key == "purchase"
        assert exc.value.requested_minor == 101
        assert exc.value.held_minor == 100
        assert pool.available_balance == usd(100)

    def test_non_positive_reserve_is_rejected(self, ids: SequentialIds) -> None:
        with pytest.raises(NonPositiveAmountError):
            funded_pool(ids).reserve(usd(-1), "res-1", PROPOSAL)


class TestCommit:
    def test_commit_moves_reserved_to_spent(self, ids: SequentialIds) -> None:
        pool = funded_pool(ids)
        pool.reserve(usd(1200), "res-1", PROPOSAL)
        pool.commit(usd(1200), "com-1", PROPOSAL)
        assert pool.reserved_balance == usd(0)
        assert pool.spent_balance == usd(1200)

    def test_commit_beyond_reserved_is_refused(self, ids: SequentialIds) -> None:
        pool = funded_pool(ids)
        pool.reserve(usd(100), "res-1", PROPOSAL)
        with pytest.raises(InsufficientFundsError):
            pool.commit(usd(101), "com-1", PROPOSAL)

    def test_non_positive_commit_is_rejected(self, ids: SequentialIds) -> None:
        with pytest.raises(NonPositiveAmountError):
            funded_pool(ids).commit(usd(0), "com-1", PROPOSAL)


class TestRelease:
    def test_release_returns_reserved_funds(self, ids: SequentialIds) -> None:
        pool = funded_pool(ids)
        pool.reserve(usd(1200), "res-1", PROPOSAL)
        pool.release(usd(1200), "rel-1", PROPOSAL)
        assert pool.reserved_balance == usd(0)
        assert pool.available_balance == usd(1800)

    def test_release_beyond_reserved_is_refused(self, ids: SequentialIds) -> None:
        pool = funded_pool(ids)
        pool.reserve(usd(100), "res-1", PROPOSAL)
        with pytest.raises(InsufficientFundsError):
            pool.release(usd(101), "rel-1", PROPOSAL)

    def test_non_positive_release_is_rejected(self, ids: SequentialIds) -> None:
        with pytest.raises(NonPositiveAmountError):
            funded_pool(ids).release(usd(0), "rel-1", PROPOSAL)


def contingency_pool(ids: SequentialIds, amount: int = 100) -> BudgetPool:
    pool = BudgetPool.open(ids, MISSION, PoolKind.CONTINGENCY)
    pool.allocate(funding_account(), usd(amount), "fund-c")
    return pool


class TestTransferFromContingency:
    def test_transfer_moves_available_and_allocation_together(self, ids: SequentialIds) -> None:
        contingency = contingency_pool(ids)
        purchase = funded_pool(ids)
        entry = purchase.transfer_from_contingency(contingency, usd(100), "tr-1")
        assert contingency.available_balance == usd(0)
        assert contingency.allocated == usd(0)
        assert purchase.available_balance == usd(1900)
        assert purchase.allocated == usd(1900)
        assert entry.lines[0].account_id == contingency.accounts.available.id
        assert entry.lines[1].account_id == purchase.accounts.available.id

    def test_both_pools_keep_the_identity_after_a_transfer(self, ids: SequentialIds) -> None:
        contingency = contingency_pool(ids)
        purchase = funded_pool(ids)
        purchase.reserve(usd(1200), "res-1", PROPOSAL)
        purchase.commit(usd(700), "com-1", PROPOSAL)
        purchase.transfer_from_contingency(contingency, usd(40), "tr-1")
        for pool in (contingency, purchase):
            total = (
                pool.available_balance.amount_minor
                + pool.reserved_balance.amount_minor
                + pool.spent_balance.amount_minor
            )
            assert total == pool.allocated.amount_minor

    def test_transfer_from_a_non_contingency_source_is_refused(self, ids: SequentialIds) -> None:
        source = funded_pool(ids)
        target = BudgetPool.open(ids, MISSION, PoolKind.BENCHMARK)
        with pytest.raises(InvalidTransferError):
            target.transfer_from_contingency(source, usd(1), "tr-1")
        assert source.available_balance == usd(1800)
        assert target.available_balance == usd(0)

    def test_transfer_of_a_pool_into_itself_is_refused(self, ids: SequentialIds) -> None:
        pool = contingency_pool(ids)
        with pytest.raises(InvalidTransferError):
            pool.transfer_from_contingency(pool, usd(1), "tr-1")

    def test_transfer_across_missions_is_refused(self, ids: SequentialIds) -> None:
        foreign = BudgetPool.open(ids, OTHER_MISSION, PoolKind.CONTINGENCY)
        target = funded_pool(ids)
        with pytest.raises(InvalidTransferError):
            target.transfer_from_contingency(foreign, usd(1), "tr-1")

    def test_transfer_beyond_contingency_available_is_refused(self, ids: SequentialIds) -> None:
        source = contingency_pool(ids, amount=50)
        target = BudgetPool.open(ids, MISSION, PoolKind.PURCHASE)
        with pytest.raises(InsufficientFundsError) as exc:
            target.transfer_from_contingency(source, usd(51), "tr-1")
        assert exc.value.pool_key == "contingency"

    def test_non_positive_transfer_is_rejected(self, ids: SequentialIds) -> None:
        source = contingency_pool(ids)
        target = BudgetPool.open(ids, MISSION, PoolKind.PURCHASE)
        with pytest.raises(NonPositiveAmountError):
            target.transfer_from_contingency(source, usd(0), "tr-1")

    def test_cross_currency_transfer_moves_nothing(self, ids: SequentialIds) -> None:
        source = BudgetPool.open(ids, MISSION, PoolKind.CONTINGENCY, currency="EUR")
        source.allocate(funding_account(currency="EUR"), Money(100, "EUR"), "fund-c")
        target = funded_pool(ids)
        with pytest.raises(CurrencyMismatchError):
            target.transfer_from_contingency(source, Money(50, "EUR"), "tr-1")
        assert source.available_balance == Money(100, "EUR")
        assert source.allocated == Money(100, "EUR")
        assert target.available_balance == usd(1800)
        assert target.allocated == usd(1800)


_World = tuple[Account, BudgetPool, BudgetPool]

POOL_OPS = (
    "fund_contingency",
    "fund_purchase",
    "reserve",
    "commit",
    "release",
    "transfer",
)


def _apply_op(op: str, amount: Money, key: str, world: _World) -> int:
    """Run one movement; report the minor units newly funded from outside."""
    funding, contingency, purchase = world
    try:
        if op == "fund_contingency":
            contingency.allocate(funding, amount, key)
        elif op == "fund_purchase":
            purchase.allocate(funding, amount, key)
        elif op == "reserve":
            purchase.reserve(amount, key, PROPOSAL)
        elif op == "commit":
            purchase.commit(amount, key, PROPOSAL)
        elif op == "release":
            purchase.release(amount, key, PROPOSAL)
        else:
            purchase.transfer_from_contingency(contingency, amount, key)
    except InsufficientFundsError:
        return 0
    return amount.amount_minor if op.startswith("fund_") else 0


def _assert_pool_identity(pool: BudgetPool) -> None:
    parts = (pool.available_balance, pool.reserved_balance, pool.spent_balance)
    assert all(part.amount_minor >= 0 for part in parts)
    assert sum(part.amount_minor for part in parts) == pool.allocated.amount_minor


class TestPoolIdentityProperties:
    """design/07 §5: the pool identity must survive any op sequence, transfers included."""

    @given(
        ops=st.lists(
            st.tuples(st.sampled_from(POOL_OPS), st.integers(min_value=1, max_value=500)),
            max_size=25,
        )
    )
    def test_any_operation_sequence_preserves_both_pool_identities(
        self, ops: list[tuple[str, int]]
    ) -> None:
        ids = SequentialIds()
        world: _World = (
            funding_account(),
            BudgetPool.open(ids, MISSION, PoolKind.CONTINGENCY),
            BudgetPool.open(ids, MISSION, PoolKind.PURCHASE),
        )
        funded = 0
        for index, (op, amount) in enumerate(ops):
            funded += _apply_op(op, usd(amount), f"{op}-{index}", world)
            _assert_pool_identity(world[1])
            _assert_pool_identity(world[2])
        assert world[1].allocated.amount_minor + world[2].allocated.amount_minor == funded


class TestFundingIdentity:
    def test_funding_balance_equals_minus_total_allocated(self, ids: SequentialIds) -> None:
        funding = funding_account()
        pools = {
            PoolKind.BENCHMARK: 100,
            PoolKind.PURCHASE: 1800,
            PoolKind.CONTINGENCY: 100,
        }
        entries: list[JournalEntry] = []
        opened: list[BudgetPool] = []
        for kind, amount in pools.items():
            pool = BudgetPool.open(ids, MISSION, kind)
            entries.append(pool.allocate(funding, usd(amount), f"fund-{kind}"))
            opened.append(pool)
        total_allocated = sum(p.allocated.amount_minor for p in opened)
        assert total_allocated == 2000
        assert net_on_account(entries, funding.id) == -total_allocated

    def test_pool_identity_available_plus_reserved_plus_spent_equals_allocation(
        self, ids: SequentialIds
    ) -> None:
        pool = funded_pool(ids)
        pool.reserve(usd(1200), "res-1", PROPOSAL)
        pool.commit(usd(700), "com-1", PROPOSAL)
        total = (
            pool.available_balance.amount_minor
            + pool.reserved_balance.amount_minor
            + pool.spent_balance.amount_minor
        )
        assert total == pool.allocated.amount_minor
