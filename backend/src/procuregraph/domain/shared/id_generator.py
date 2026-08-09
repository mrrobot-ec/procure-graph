"""IdGenerator protocol: the injected source of new ids (uuid4 in domain code is banned)."""

from __future__ import annotations

from typing import Protocol
from uuid import UUID


class IdGenerator(Protocol):
    """Provides fresh unique identifiers; injected, never called ad hoc."""

    def new_id(self) -> UUID:
        """Return a fresh unique identifier."""
        ...
