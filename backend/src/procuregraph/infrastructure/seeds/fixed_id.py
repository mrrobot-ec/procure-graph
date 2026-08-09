"""Pinned identifier adapter for idempotent seed runs."""

from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class FixedId:
    """Always return the configured identifier."""

    value: UUID

    def new_id(self) -> UUID:
        return self.value


__all__ = ["FixedId"]
