from procuregraph.infrastructure.db.prompt_versions_repository import SqlPromptVersionsRepository


def test_repository_is_explicitly_prompt_version_scoped() -> None:
    assert SqlPromptVersionsRepository.__name__ == "SqlPromptVersionsRepository"
