"""Small async SQLAlchemy-result fakes for query-adapter unit tests."""

from __future__ import annotations

from collections.abc import Iterable


class FakeMappings:
    def __init__(self, rows: Iterable[dict[str, object]]) -> None:
        self._rows = list(rows)

    def all(self):
        return self._rows

    def one(self):
        assert len(self._rows) == 1
        return self._rows[0]

    def one_or_none(self):
        assert len(self._rows) <= 1
        return self._rows[0] if self._rows else None


class FakeResult:
    def __init__(self, rows: Iterable[dict[str, object]]) -> None:
        self._rows = rows

    def mappings(self):
        return FakeMappings(self._rows)


class FakeSession:
    def __init__(self, results=(), scalars=()) -> None:
        self._results = iter(results)
        self._scalars = iter(scalars)
        self.statements = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        return None

    async def execute(self, statement):
        self.statements.append(statement)
        return FakeResult(next(self._results))

    async def scalar(self, statement):
        self.statements.append(statement)
        return next(self._scalars)


class FakeSessions:
    def __init__(self, session: FakeSession) -> None:
        self.session = session

    def __call__(self):
        return self.session
