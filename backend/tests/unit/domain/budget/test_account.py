"""Account wiring invariants and identity semantics."""

from uuid import UUID

import pytest

from procuregraph.domain.budget.account import Account, AccountKind, PoolAccounts
from procuregraph.domain.budget.errors import InvalidAccountError
from procuregraph.domain.shared.ids import AccountId, PoolId
from tests.unit.domain.budget.conftest import MISSION

POOL = PoolId(UUID(int=0x10))


def account(kind: AccountKind, pool_id: PoolId | None = POOL, uid: int = 1) -> Account:
    return Account(AccountId(UUID(int=uid)), MISSION, pool_id, kind, "USD")


class TestAccountInvariant:
    def test_funding_account_has_no_pool(self) -> None:
        assert account(AccountKind.FUNDING, pool_id=None).kind is AccountKind.FUNDING

    def test_pool_account_has_a_pool(self) -> None:
        assert account(AccountKind.AVAILABLE).pool_id == POOL

    def test_funding_account_with_a_pool_is_rejected(self) -> None:
        with pytest.raises(InvalidAccountError):
            account(AccountKind.FUNDING)

    @pytest.mark.parametrize(
        "kind", [AccountKind.AVAILABLE, AccountKind.RESERVED, AccountKind.SPENT]
    )
    def test_pool_account_without_a_pool_is_rejected(self, kind: AccountKind) -> None:
        with pytest.raises(InvalidAccountError):
            account(kind, pool_id=None)


class TestIdentity:
    def test_accounts_with_the_same_id_are_equal(self) -> None:
        assert account(AccountKind.AVAILABLE) == account(AccountKind.SPENT)
        assert hash(account(AccountKind.AVAILABLE)) == hash(account(AccountKind.SPENT))

    def test_accounts_with_different_ids_differ(self) -> None:
        assert account(AccountKind.AVAILABLE, uid=1) != account(AccountKind.AVAILABLE, uid=2)

    def test_comparison_with_a_non_account_is_not_equality(self) -> None:
        assert account(AccountKind.AVAILABLE) != "not-an-account"


class TestPoolAccounts:
    def test_correctly_kinded_triple_is_accepted(self) -> None:
        accounts = PoolAccounts(
            available=account(AccountKind.AVAILABLE, uid=1),
            reserved=account(AccountKind.RESERVED, uid=2),
            spent=account(AccountKind.SPENT, uid=3),
        )
        assert accounts.available.kind is AccountKind.AVAILABLE

    @pytest.mark.parametrize("slot", ["available", "reserved", "spent"])
    def test_wrongly_kinded_slot_is_rejected(self, slot: str) -> None:
        good = {
            "available": account(AccountKind.AVAILABLE, uid=1),
            "reserved": account(AccountKind.RESERVED, uid=2),
            "spent": account(AccountKind.SPENT, uid=3),
        }
        wrong_kind = {
            "available": AccountKind.SPENT,
            "reserved": AccountKind.AVAILABLE,
            "spent": AccountKind.RESERVED,
        }[slot]
        good[slot] = account(wrong_kind, uid=4)
        with pytest.raises(InvalidAccountError):
            PoolAccounts(**good)


def test_kinds_are_lowercase_strings_mirroring_the_db_check() -> None:
    assert [k.value for k in AccountKind] == ["funding", "available", "reserved", "spent"]
