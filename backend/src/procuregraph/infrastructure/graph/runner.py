"""MissionRunner: version-stamped, single-flight invoke and resume (thread = mission).

Every run holds the mission's advisory lock; resume first loads the checkpoint
and fails loudly on a graph/schema version mismatch — there is no silent
topology migration. All runs use durability=_SYNC (payment graph > perf).
"""

from __future__ import annotations

from typing import Final, cast

from langchain_core.runnables import RunnableConfig
from langgraph.types import Command, Durability

from procuregraph.infrastructure.graph.build import MissionGraph
from procuregraph.infrastructure.graph.errors import MissionBusyError
from procuregraph.infrastructure.graph.single_flight import SingleFlight
from procuregraph.infrastructure.graph.state import MissionState
from procuregraph.infrastructure.graph.versions import ensure_version_compatible

_SYNC: Final[Durability] = "sync"


def thread_config(mission_id: str) -> RunnableConfig:
    return {"configurable": {"thread_id": mission_id}}


class MissionRunner:
    """The only entry points that may invoke or resume a mission graph."""

    def __init__(self, graph: MissionGraph, single_flight: SingleFlight) -> None:
        self._graph = graph
        self._single_flight = single_flight

    async def start(self, mission_id: str, state: MissionState) -> dict[str, object]:
        """Invoke a fresh mission thread under the single-flight lock."""
        async with self._single_flight.guard(mission_id) as acquired:
            if not acquired:
                raise MissionBusyError(mission_id)
            result = await self._graph.ainvoke(state, thread_config(mission_id), durability=_SYNC)
            return cast(dict[str, object], result)

    async def resume(self, mission_id: str, resume_value: dict[str, object]) -> dict[str, object]:
        """Resume an interrupted thread; version mismatch fails loudly first."""
        async with self._single_flight.guard(mission_id) as acquired:
            if not acquired:
                raise MissionBusyError(mission_id)
            snapshot = await self._graph.aget_state(thread_config(mission_id))
            ensure_version_compatible(snapshot.values)
            result = await self._graph.ainvoke(
                Command(resume=resume_value), thread_config(mission_id), durability=_SYNC
            )
            return cast(dict[str, object], result)
