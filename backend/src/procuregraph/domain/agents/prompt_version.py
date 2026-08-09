"""PromptVersion: an immutable prompt snapshot; gating stamps a new value once."""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from datetime import datetime

from procuregraph.domain.agents.errors import AlreadyGatedError, InvalidPromptVersionError
from procuregraph.domain.shared.ids import AgentId, PromptVersionId


@dataclass(frozen=True)
class PromptVersion:
    """One immutable prompt version.

    Invariant: content and hashes never change; gated_at moves NULL→value
    exactly once (the DB trigger mirrors this).
    """

    id: PromptVersionId
    agent_id: AgentId
    version: int
    content: str
    content_hash: str
    boilerplate_hash: str
    gated_at: datetime | None = None

    def __post_init__(self) -> None:
        if self.version < 1:
            raise InvalidPromptVersionError(f"version must be >= 1, got {self.version}")
        if not self.content:
            raise InvalidPromptVersionError("prompt content must be non-empty")
        if not self.content_hash or not self.boilerplate_hash:
            raise InvalidPromptVersionError("prompt versions require both hashes")

    @property
    def is_gated(self) -> bool:
        return self.gated_at is not None

    def gate(self, gated_at: datetime) -> PromptVersion:
        """Return a copy stamped as gated; a second stamp is refused."""
        if self.gated_at is not None:
            raise AlreadyGatedError(f"prompt version {self.version} is already gated")
        return dataclasses.replace(self, gated_at=gated_at)
