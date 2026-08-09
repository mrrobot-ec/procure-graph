"""Seeded IDs are deterministic uuid5 values of mission seed plus counter."""

from uuid import NAMESPACE_URL, uuid5

import pytest

from procuregraph.infrastructure.rails.rain.ids import SeededIdGenerator


def test_seed_and_counter_determine_ids() -> None:
    ids = SeededIdGenerator("mission-42")

    assert ids.new_id() == uuid5(NAMESPACE_URL, "mission-42:1")
    assert ids.new_id() == uuid5(NAMESPACE_URL, "mission-42:2")
    assert SeededIdGenerator("mission-42").new_id() == uuid5(NAMESPACE_URL, "mission-42:1")


def test_seed_is_required() -> None:
    with pytest.raises(ValueError, match="mission seed"):
        SeededIdGenerator("")
