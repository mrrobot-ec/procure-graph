"""ScoringPolicyVersion: the versioned+hashed config a selection was scored under."""

from __future__ import annotations

from dataclasses import dataclass

from procuregraph.domain.scoring.errors import InvalidScoringPolicyError


@dataclass(frozen=True)
class ScoringPolicyVersion:
    """Identifies the exact scoring-policy config recorded on the selection event."""

    version: str
    content_hash: str

    def __post_init__(self) -> None:
        if not self.version:
            raise InvalidScoringPolicyError("scoring policy requires a version id")
        if not self.content_hash:
            raise InvalidScoringPolicyError("scoring policy requires a content hash")
