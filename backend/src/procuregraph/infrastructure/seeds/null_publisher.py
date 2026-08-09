"""No-subscriber event publisher used by offline seed commands."""

from collections.abc import Sequence

from procuregraph.domain.shared.events import DomainEvent


class NullEventPublisher:
    """Accept committed events when no process-local subscribers exist."""

    async def publish(self, events: Sequence[DomainEvent]) -> None:
        del events


__all__ = ["NullEventPublisher"]
