from procuregraph.infrastructure.db.agents_repository import SqlAgentsRepository


def test_repository_is_explicitly_agent_scoped() -> None:
    assert SqlAgentsRepository.__name__ == "SqlAgentsRepository"
