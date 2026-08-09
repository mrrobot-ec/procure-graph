"""Agent registry domain events."""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from procuregraph.domain.shared.events import DomainEvent
from procuregraph.domain.shared.ids import AgentId, GrantId, PromptVersionId


@dataclass(frozen=True)
class AgentCreated(DomainEvent):
    event_type: ClassVar[str] = "agent_created"
    agent_id: AgentId
    name: str


@dataclass(frozen=True)
class PromptVersionGated(DomainEvent):
    event_type: ClassVar[str] = "prompt_version_gated"
    agent_id: AgentId
    prompt_version_id: PromptVersionId


@dataclass(frozen=True)
class AgentActivated(DomainEvent):
    event_type: ClassVar[str] = "agent_activated"
    agent_id: AgentId
    prompt_version_id: PromptVersionId


@dataclass(frozen=True)
class AgentFrozen(DomainEvent):
    event_type: ClassVar[str] = "agent_frozen"
    agent_id: AgentId


@dataclass(frozen=True)
class SpendGrantRevoked(DomainEvent):
    event_type: ClassVar[str] = "spend_grant_revoked"
    agent_id: AgentId
    grant_id: GrantId
