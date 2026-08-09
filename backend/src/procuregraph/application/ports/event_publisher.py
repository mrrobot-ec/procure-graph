"""EventPublisher port: hands committed domain events to the outbox/in-process handlers."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from procuregraph.domain.shared.events import DomainEvent


class EventPublisher(Protocol):
    """Publishes domain events after the owning transaction has committed."""

    async def publish(self, events: Sequence[DomainEvent]) -> None:
        """Deliver the events; implementations must be idempotent per event."""
        ...
