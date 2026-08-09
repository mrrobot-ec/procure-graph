"""Backend-only hidden sets: keyed buyer fixtures, stripped provider tickets."""

import json
from pathlib import Path

import pytest

from procuregraph.application.ports.hidden_sets import HiddenTicket, UnknownHiddenSetError
from procuregraph.infrastructure.seeds.hidden_sets import (
    AUDITION_SET_PATH,
    HOLDOUT_SET_PATH,
    FileHiddenSets,
    HiddenSet,
    InvalidHiddenSetError,
    load_hidden_set,
)


def _write_set(path: Path, set_id: str, items: list[dict[str, str]]) -> Path:
    path.write_text(json.dumps({"set_id": set_id, "items": items}), encoding="utf-8")
    return path


def _item(ticket_id: str, text: str, label: str = "billing") -> dict[str, str]:
    return {"id": ticket_id, "language": "en", "text": text, "expected_label": label}


def test_shipped_sets_are_keyed_buyer_side_and_disjoint() -> None:
    hidden = FileHiddenSets.from_fixtures()
    audition = hidden.tickets("audition-set-v1")
    holdout = hidden.tickets("holdout-v1")
    assert len(audition) == 100
    assert len(holdout) == 250
    assert set(hidden.answer_key("audition-set-v1")) == {ticket.id for ticket in audition}
    assert set(hidden.answer_key("holdout-v1")) == {ticket.id for ticket in holdout}
    assert {ticket.text for ticket in audition}.isdisjoint(ticket.text for ticket in holdout)
    assert all(not hasattr(ticket, "expected_label") for ticket in audition + holdout)


def test_shipped_files_are_the_canonical_backend_answer_keys() -> None:
    assert AUDITION_SET_PATH.parent.name == "fixtures"
    assert HOLDOUT_SET_PATH.parent == AUDITION_SET_PATH.parent
    assert "expected_label" in AUDITION_SET_PATH.read_text(encoding="utf-8")


def test_unknown_reference_fails_instead_of_grading_an_empty_key() -> None:
    hidden = FileHiddenSets.from_fixtures()
    with pytest.raises(UnknownHiddenSetError, match="known"):
        hidden.tickets("not-a-set")


def test_duplicate_ticket_ids_are_rejected(tmp_path: Path) -> None:
    path = _write_set(
        tmp_path / "duplicate.json",
        "duplicate",
        [_item("ticket-1", "first"), _item("ticket-1", "second")],
    )
    with pytest.raises(InvalidHiddenSetError, match="duplicate ticket ids"):
        load_hidden_set(path)


def test_unknown_labels_are_rejected(tmp_path: Path) -> None:
    path = _write_set(tmp_path / "unknown.json", "unknown", [_item("ticket-1", "text", "x")])
    with pytest.raises(InvalidHiddenSetError, match="unknown expected labels"):
        load_hidden_set(path)


def test_duplicate_set_ids_are_rejected() -> None:
    first = HiddenSet("same", (HiddenTicket("one", "first"),), {"one": "billing"})
    second = HiddenSet("same", (HiddenTicket("two", "second"),), {"two": "billing"})
    with pytest.raises(InvalidHiddenSetError, match="share one set_id"):
        FileHiddenSets((first, second))


def test_overlapping_ticket_text_is_rejected() -> None:
    first = HiddenSet("first", (HiddenTicket("one", "same"),), {"one": "billing"})
    second = HiddenSet("second", (HiddenTicket("two", "same"),), {"two": "billing"})
    with pytest.raises(InvalidHiddenSetError, match="share ticket text"):
        FileHiddenSets((first, second))
