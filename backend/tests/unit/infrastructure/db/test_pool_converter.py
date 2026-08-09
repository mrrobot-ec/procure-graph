from uuid import UUID

from procuregraph.infrastructure.db import pool_converter
from tests.unit.infrastructure.db.conftest import pool, uid


def test_pool_and_account_round_trip_with_balances() -> None:
    source = pool()
    row, account_rows = pool_converter.from_domain(source)
    balances = {
        UUID(str(source.accounts.available.id)): 7_000,
        UUID(str(source.accounts.reserved.id)): 600,
        UUID(str(source.accounts.spent.id)): 400,
    }
    restored = pool_converter.to_domain(row, account_rows, balances)
    assert restored.id == source.id
    assert restored.available_balance.amount_minor == 7_000
    assert restored.reserved_balance.amount_minor == 600
    assert restored.spent_balance.amount_minor == 400
    assert restored.allocated.amount_minor == 8_000


def test_funding_account_and_missing_balances_round_trip() -> None:
    source = pool()
    row, account_rows = pool_converter.from_domain(source)
    row["parent_id"] = uid(99)
    restored = pool_converter.to_domain(row, account_rows, {})
    assert restored.parent_id == uid(99)
    funding = source.accounts.available
    funding_row = pool_converter.account_from_domain(funding)
    assert pool_converter.account_to_domain(funding_row) == funding
    assert restored.allocated.amount_minor == 0
