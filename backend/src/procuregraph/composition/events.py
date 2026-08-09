"""Mission event streaming adapter assembly."""

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncEngine

from procuregraph.composition.settings import Settings
from procuregraph.infrastructure.events.broadcaster import EventBroadcaster
from procuregraph.infrastructure.events.config import listen_dsn
from procuregraph.infrastructure.events.hub import MissionEventHub
from procuregraph.infrastructure.events.listener import PostgresListener
from procuregraph.infrastructure.events.reader import EventEnricher, EventReader


@dataclass(frozen=True)
class EventBundle:
    hub: MissionEventHub
    reader: EventReader
    broadcaster: EventBroadcaster


def build_events(
    settings: Settings, engine: AsyncEngine, enricher: EventEnricher | None = None
) -> EventBundle:
    hub = MissionEventHub()
    reader = EventReader(engine, enricher)
    broadcaster = EventBroadcaster(
        source=reader,
        hub=hub,
        notifications=PostgresListener(listen_dsn(settings.database_url)).notifications,
        poll_interval_seconds=settings.events.poll_interval_seconds,
    )
    return EventBundle(hub, reader, broadcaster)
