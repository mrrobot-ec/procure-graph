from typing import cast

from procuregraph.application.ports.unit_of_work import UnitOfWork
from procuregraph.infrastructure.db.unit_of_work import SqlAlchemyUnitOfWork


def as_contract(value: SqlAlchemyUnitOfWork) -> UnitOfWork:
    return value


def test_uow_is_the_sqlalchemy_binding() -> None:
    assert SqlAlchemyUnitOfWork.__name__ == "SqlAlchemyUnitOfWork"
    sentinel = cast(SqlAlchemyUnitOfWork, object())
    assert as_contract(sentinel) is sentinel
