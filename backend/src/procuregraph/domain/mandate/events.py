"""Mandate domain events."""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from procuregraph.domain.shared.events import DomainEvent
from procuregraph.domain.shared.ids import MissionId
from procuregraph.domain.shared.money import Money


@dataclass(frozen=True)
class MandateCompiled(DomainEvent):
    event_type: ClassVar[str] = "mandate_compiled"
    mission_id: MissionId
    budget: Money


@dataclass(frozen=True)
class PoolsFunded(DomainEvent):
    event_type: ClassVar[str] = "pools_funded"
    mission_id: MissionId
    total_allocated: Money


@dataclass(frozen=True)
class MandateCompleted(DomainEvent):
    event_type: ClassVar[str] = "mandate_completed"
    mission_id: MissionId


@dataclass(frozen=True)
class MandateFrozen(DomainEvent):
    event_type: ClassVar[str] = "mandate_frozen"
    mission_id: MissionId


@dataclass(frozen=True)
class MandateFailed(DomainEvent):
    event_type: ClassVar[str] = "mandate_failed"
    mission_id: MissionId
