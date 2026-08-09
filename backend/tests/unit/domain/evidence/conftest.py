"""Shared builders for evidence-domain tests."""

from datetime import UTC, datetime
from uuid import UUID

from procuregraph.domain.evidence.envelope import EventDraft
from procuregraph.domain.evidence.hashing import JsonValue
from procuregraph.domain.shared.ids import MissionId

MISSION = MissionId(UUID("00000000-0000-0000-0000-0000000000d1"))
INSTANT = datetime(2026, 8, 4, 12, 0, 0, tzinfo=UTC)


def draft(
    event_type: str = "mandate_compiled",
    payload: dict[str, JsonValue] | None = None,
    occurred_at: datetime = INSTANT,
) -> EventDraft:
    return EventDraft(
        event_type=event_type,
        occurred_at=occurred_at,
        payload=payload if payload is not None else {"budget_minor": 2000},
    )
