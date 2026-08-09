"""DomainEvent base: subclasses are frozen records with an event_type."""

import dataclasses
from typing import ClassVar

import pytest

from procuregraph.domain.shared.events import DomainEvent


@dataclasses.dataclass(frozen=True)
class SampleEvent(DomainEvent):
    event_type: ClassVar[str] = "sample_happened"
    detail: str


def test_subclasses_carry_an_event_type_and_fields() -> None:
    event = SampleEvent(detail="x")
    assert event.event_type == "sample_happened"
    assert event.detail == "x"


def test_events_are_immutable() -> None:
    event = SampleEvent(detail="x")
    with pytest.raises(dataclasses.FrozenInstanceError):
        event.detail = "y"  # type: ignore[misc]  # mutation intentionally verifies frozen-state rejection
