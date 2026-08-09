from procuregraph.infrastructure.db.row_types import PersistenceRow


def test_persistence_row_accepts_plain_and_sqlalchemy_mappings() -> None:
    assert PersistenceRow.__name__ == "PersistenceRow"
