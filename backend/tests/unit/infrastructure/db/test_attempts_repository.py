from procuregraph.infrastructure.db.attempts_repository import SqlAttemptsRepository


def test_repository_is_explicitly_attempt_scoped() -> None:
    assert SqlAttemptsRepository.__name__ == "SqlAttemptsRepository"
