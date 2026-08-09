"""MissionRunnerPort: advisory-lock single-flight graph execution."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from procuregraph.application.ports.mission_queries import MissionReadModel
from procuregraph.domain.shared.ids import MissionId


class MissionRunDisposition(StrEnum):
    """Graph-run admission outcomes relevant to the API."""

    ACCEPTED = "accepted"
    ALREADY_RUNNING = "already_running"
    NOT_FOUND = "not_found"


@dataclass(frozen=True, slots=True)
class MissionRunResult:
    """A typed admission outcome and the accepted run's mission projection."""

    disposition: MissionRunDisposition
    mission: MissionReadModel | None = None


class MissionRunnerPort(Protocol):
    """Starts at most one advisory-locked graph run for a mission."""

    async def run(self, mission_id: MissionId) -> MissionRunResult:
        """Accept the run or report missing/already-running state."""
        ...
