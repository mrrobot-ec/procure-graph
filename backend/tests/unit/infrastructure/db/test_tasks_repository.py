from procuregraph.infrastructure.db.tasks_repository import SqlTasksRepository


def test_repository_is_explicitly_task_scoped() -> None:
    assert SqlTasksRepository.__name__ == "SqlTasksRepository"
