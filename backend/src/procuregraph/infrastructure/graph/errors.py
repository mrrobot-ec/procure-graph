"""Typed failures raised by the mission graph runtime."""

from __future__ import annotations


class GraphRuntimeError(RuntimeError):
    """Base error for exceptional mission-graph failures."""


class GraphVersionMismatchError(GraphRuntimeError):
    """A checkpointed mission cannot resume on a different deployed graph."""

    def __init__(self, stored: str, deployed: str) -> None:
        super().__init__(
            f"mission was checkpointed by graph {stored!r}; deployed graph is {deployed!r} — "
            "resuming across topology versions is refused (no silent migration)"
        )
        self.stored = stored
        self.deployed = deployed


class StateSchemaMismatchError(GraphRuntimeError):
    """A checkpointed mission carries an incompatible state schema version."""

    def __init__(self, stored: int, deployed: int) -> None:
        super().__init__(f"mission state schema {stored} does not match deployed schema {deployed}")
        self.stored = stored
        self.deployed = deployed


class MissionBusyError(GraphRuntimeError):
    """A second invocation tried to run a mission thread already in flight."""

    def __init__(self, mission_id: str) -> None:
        super().__init__(f"mission {mission_id} is already running (single-flight lock held)")
        self.mission_id = mission_id


class MissingStateError(GraphRuntimeError):
    """A node needed a state key that the preceding topology should have set."""

    def __init__(self, key: str) -> None:
        super().__init__(f"mission state is missing required key {key!r}")
        self.key = key
