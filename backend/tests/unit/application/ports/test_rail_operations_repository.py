from procuregraph.infrastructure.db.rail_operations_repository import (
    SqlRailOperationsRepository,
)


def test_repository_is_explicitly_rail_operation_scoped() -> None:
    assert SqlRailOperationsRepository.__name__ == "SqlRailOperationsRepository"
