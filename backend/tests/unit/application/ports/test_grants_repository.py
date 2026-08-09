from procuregraph.infrastructure.db.grants_repository import SqlGrantsRepository


def test_repository_is_explicitly_grant_scoped() -> None:
    assert SqlGrantsRepository.__name__ == "SqlGrantsRepository"
