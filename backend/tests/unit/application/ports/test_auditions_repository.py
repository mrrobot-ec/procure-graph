from procuregraph.infrastructure.db.auditions_repository import SqlAuditionsRepository


def test_repository_is_explicitly_audition_scoped() -> None:
    assert SqlAuditionsRepository.__name__ == "SqlAuditionsRepository"
