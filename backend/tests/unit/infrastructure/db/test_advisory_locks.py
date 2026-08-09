"""PostgresMissionLocks: acquire-or-refuse, held for the whole run."""

from __future__ import annotations

from typing import Any

from procuregraph.infrastructure.db.advisory_locks import PostgresMissionLocks


class FakeResult:
    def __init__(self, value: bool) -> None:
        self._value = value

    def scalar_one(self) -> bool:
        return self._value


class FakeConnection:
    def __init__(self, acquired: bool, log: list[str]) -> None:
        self._acquired = acquired
        self._log = log
        self.parameters: Any = None

    async def execute(self, statement: Any, parameters: Any = None) -> FakeResult:
        del statement
        self.parameters = parameters
        return FakeResult(self._acquired)

    def begin(self) -> FakeConnection:
        return self

    async def __aenter__(self) -> FakeConnection:
        self._log.append("enter")
        return self

    async def __aexit__(self, *exc: object) -> None:
        self._log.append("exit")


class FakeEngine:
    def __init__(self, acquired: bool) -> None:
        self.acquired = acquired
        self.log: list[str] = []
        self.connection = FakeConnection(acquired, self.log)

    def connect(self) -> FakeConnection:
        return self.connection


async def test_the_winner_holds_the_lock_for_the_body_and_releases_after() -> None:
    engine = FakeEngine(acquired=True)
    locks = PostgresMissionLocks(engine)  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional

    async with locks.hold(42) as acquired:
        assert acquired is True
        # The transaction is still open here: that is what makes it a lock.
        assert engine.log.count("exit") == 0

    assert engine.log.count("exit") >= 1
    assert engine.connection.parameters == {"key": 42}


async def test_a_loser_is_told_so_rather_than_blocking() -> None:
    locks = PostgresMissionLocks(FakeEngine(acquired=False))  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional

    async with locks.hold(42) as acquired:
        assert acquired is False
