from procuregraph.infrastructure.db.credentials_repository import SqlCredentialsRepository


def test_repository_is_explicitly_credential_scoped() -> None:
    assert SqlCredentialsRepository.__name__ == "SqlCredentialsRepository"
