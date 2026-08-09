from procuregraph.infrastructure.db.ledger_head_repository import SqlLedgerHeadRepository


def test_repository_is_explicitly_ledger_head_scoped() -> None:
    assert SqlLedgerHeadRepository.__name__ == "SqlLedgerHeadRepository"
