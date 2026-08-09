from types import TracebackType
from typing import Self

import pytest
from sqlalchemy.exc import DBAPIError

from procuregraph.application.ports.unit_of_work import UnitOfWork
from procuregraph.infrastructure.db.retry import (
    is_retryable,
    run_with_transaction_retry,
    sqlstate,
)


class DriverError(Exception):
    def __init__(self, state: str | None) -> None:
        self.sqlstate = state


class LegacyDriverError(Exception):
    def __init__(self, state: str | None) -> None:
        self.pgcode = state


def db_error(state: str | None, *, legacy: bool = False) -> DBAPIError:
    original = LegacyDriverError(state) if legacy else DriverError(state)
    return DBAPIError("statement", {}, original, False)


class StubUoW:
    def __init__(self) -> None:
        self.commits = 0

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        return None

    async def commit(self) -> None:
        self.commits += 1

    async def rollback(self) -> None:
        return None


def test_sqlstate_supports_modern_legacy_and_missing_driver_attributes() -> None:
    assert sqlstate(db_error("40001")) == "40001"
    assert sqlstate(db_error("40P01", legacy=True)) == "40P01"
    assert sqlstate(db_error(None)) is None
    assert is_retryable(db_error("40001"))
    assert not is_retryable(db_error("23505"))


async def test_retry_replays_whole_transaction_then_commits() -> None:
    uows: list[StubUoW] = []
    calls = 0

    def factory() -> UnitOfWork:
        value = StubUoW()
        uows.append(value)
        return value  # type: ignore[return-value]  # fake intentionally models the runtime protocol

    async def operation(_: UnitOfWork) -> str:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise db_error("40001")
        return "ok"

    assert await run_with_transaction_retry(factory, operation) == "ok"
    assert [uow.commits for uow in uows] == [0, 1]


@pytest.mark.parametrize("state", ["23505", "40001"])
async def test_retry_raises_non_retryable_or_exhausted(state: str) -> None:
    def factory() -> UnitOfWork:
        return StubUoW()  # type: ignore[return-value]  # fake intentionally models the runtime protocol

    async def operation(_: UnitOfWork) -> None:
        raise db_error(state)

    with pytest.raises(DBAPIError):
        await run_with_transaction_retry(factory, operation, max_attempts=1)


async def test_retry_validates_attempt_count_and_success_path() -> None:
    def factory() -> UnitOfWork:
        return StubUoW()  # type: ignore[return-value]  # fake intentionally models the runtime protocol

    async def operation(_: UnitOfWork) -> int:
        return 7

    assert await run_with_transaction_retry(factory, operation) == 7
    with pytest.raises(ValueError, match="positive"):
        await run_with_transaction_retry(factory, operation, max_attempts=0)
