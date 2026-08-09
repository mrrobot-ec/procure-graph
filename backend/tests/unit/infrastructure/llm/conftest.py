"""Shared LLM test fixtures: metrics on private registries and simple resolvers."""

import socket
from datetime import UTC, datetime, timedelta

import pytest
from prometheus_client import CollectorRegistry

from procuregraph.infrastructure.llm.metrics import PromptMetrics
from procuregraph.infrastructure.llm.structured import PromptSelection


@pytest.fixture(autouse=True)
def block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """A scoped mechanical guard: adapter unit tests may never open sockets."""

    def deny_network(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("network access is forbidden in LLM unit tests")

    monkeypatch.setattr(socket.socket, "connect", deny_network)
    monkeypatch.setattr(socket.socket, "connect_ex", deny_network)


class MapResolver:
    """PromptResolver over a plain dict — enough for adapter tests."""

    def __init__(self, selections: dict[str, PromptSelection]) -> None:
        self._selections = selections

    def resolve(self, role: str) -> PromptSelection:
        return self._selections[role]


class SteppingClock:
    """Deterministic Clock: each now() advances by a fixed step."""

    def __init__(self, step_seconds: float = 0.0) -> None:
        self._current = datetime(2026, 8, 4, 12, 0, 0, tzinfo=UTC)
        self._step = timedelta(seconds=step_seconds)

    def now(self) -> datetime:
        current = self._current
        self._current = current + self._step
        return current


@pytest.fixture
def registry() -> CollectorRegistry:
    return CollectorRegistry()


@pytest.fixture
def metrics(registry: CollectorRegistry) -> PromptMetrics:
    return PromptMetrics(registry=registry)


def selection(role: str, content: str = "You are a test role.") -> PromptSelection:
    return PromptSelection(name=role, version=f"{role}-v1", content=content)
