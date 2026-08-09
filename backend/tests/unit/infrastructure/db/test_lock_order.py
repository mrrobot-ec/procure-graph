from procuregraph.infrastructure.db.lock_order import ordered_account_ids
from tests.unit.infrastructure.db.conftest import uid


def test_account_lock_order_is_uuid_numeric_order() -> None:
    assert ordered_account_ids([uid(9), uid(1), uid(5)]) == (uid(1), uid(5), uid(9))
