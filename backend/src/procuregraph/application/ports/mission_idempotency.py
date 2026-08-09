"""MissionCreationIdempotencyPort: atomic API create-mission replay claims."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from procuregraph.application.ports.mission_queries import MissionReadModel


class MissionClaimDisposition(StrEnum):
    """Every atomic first-writer claim outcome from design/02."""

    CLAIMED = "claimed"
    RETRY = "retry"
    COMPLETED = "completed"
    IN_PROGRESS = "in_progress"
    FINGERPRINT_MISMATCH = "fingerprint_mismatch"


@dataclass(frozen=True, slots=True)
class MissionCreationClaim:
    """An atomic claim outcome and the stored response for completed replays."""

    disposition: MissionClaimDisposition
    response: MissionReadModel | None = None
    owner: UUID | None = None


class MissionCreationIdempotencyPort(Protocol):
    """Claims and finalizes the create-mission idempotency scope atomically."""

    async def claim(self, key: str, request_hash: str) -> MissionCreationClaim:
        """Claim new/failed work or return the winning row's disposition."""
        ...

    async def complete(
        self, key: str, request_hash: str, owner: UUID, response: MissionReadModel
    ) -> None:
        """Finalize the matching in-progress claim with its replay response."""
        ...

    async def fail(self, key: str, request_hash: str, owner: UUID) -> None:
        """Mark the matching claim retryable after a failed execution."""
        ...
