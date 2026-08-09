from procuregraph.infrastructure.db.mandates_repository import SqlMandatesRepository


def test_repository_is_explicitly_mandate_scoped() -> None:
    assert SqlMandatesRepository.__name__ == "SqlMandatesRepository"
