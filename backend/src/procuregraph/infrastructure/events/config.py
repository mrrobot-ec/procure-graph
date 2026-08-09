"""EventStreamConfig: process-boundary settings for the ledger event stream."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

EVENTS_CHANNEL: Final = "events"
DEFAULT_POLL_INTERVAL_MS: Final = 500
_POLL_INTERVAL_VARIABLE: Final = "EVENTS_POLL_INTERVAL_MS"
_SQLALCHEMY_DRIVER_PREFIX: Final = "postgresql+psycopg://"
_PLAIN_DSN_PREFIX: Final = "postgresql://"


@dataclass(frozen=True, slots=True)
class EventStreamConfig:
    """Deterministic settings for the broadcaster's missed-notification recovery poll."""

    poll_interval_ms: int = DEFAULT_POLL_INTERVAL_MS

    @classmethod
    def from_mapping(cls, environ: Mapping[str, str]) -> EventStreamConfig:
        """Read the poll interval from the environment; invalid values keep the default."""
        raw = environ.get(_POLL_INTERVAL_VARIABLE, "")
        try:
            parsed = int(raw)
        except ValueError:
            return cls()
        if parsed <= 0:
            return cls()
        return cls(poll_interval_ms=parsed)

    @property
    def poll_interval_seconds(self) -> float:
        return self.poll_interval_ms / 1000.0


def listen_dsn(database_url: str) -> str:
    """Strip the SQLAlchemy driver marker so psycopg can dial the same database."""
    return database_url.replace(_SQLALCHEMY_DRIVER_PREFIX, _PLAIN_DSN_PREFIX, 1)
