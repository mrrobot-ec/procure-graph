"""DomainEvent base type: every ledgered fact in the system derives from it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar


@dataclass(frozen=True)
class DomainEvent:
    """Base class for immutable domain events; subclasses set `event_type`."""

    event_type: ClassVar[str]
