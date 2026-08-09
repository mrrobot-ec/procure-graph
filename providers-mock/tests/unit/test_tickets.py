"""Sample-corpus loading, validation, and the audition/holdout disjointness invariant."""

import json
from pathlib import Path

import pytest

from providers_mock.tickets import (
    InvalidTicketSetError,
    OverlappingTicketSetsError,
    load_fixture_sets,
    load_ticket_set,
)


def _write_set(path: Path, set_id: str, items: list[dict[str, str]]) -> Path:
    path.write_text(json.dumps({"set_id": set_id, "items": items}), encoding="utf-8")
    return path


def _item(id_: str, text: str) -> dict[str, str]:
    return {"id": id_, "language": "en", "text": text}


def test_shipped_sample_corpora_load_and_are_disjoint():
    audition, holdout = load_fixture_sets()
    assert audition.set_id == "sample-audition-v1"
    assert holdout.set_id == "sample-holdout-v1"
    assert len(audition.items) == 20
    assert len(holdout.items) == 10


def test_shipped_corpora_are_multilingual():
    audition, holdout = load_fixture_sets()
    assert len({item.language for item in audition.items}) >= 4
    assert len({item.language for item in holdout.items}) >= 2


def test_no_shipped_ticket_carries_an_expected_label():
    """The blind audition is graded buyer-side; a key here would defeat it."""
    for path in (Path("fixtures/audition_set.json"), Path("fixtures/holdout_set.json")):
        raw = json.loads(path.read_text(encoding="utf-8"))
        assert all("expected_label" not in item for item in raw["items"])


def test_an_expected_label_in_a_corpus_is_rejected(tmp_path: Path):
    item = {"id": "a-1", "language": "en", "text": "text", "expected_label": "billing"}
    path = _write_set(tmp_path / "keyed.json", "keyed", [item])
    with pytest.raises(InvalidTicketSetError, match="answer key"):
        load_ticket_set(path)


def test_duplicate_ids_rejected(tmp_path: Path):
    path = _write_set(
        tmp_path / "dup.json", "dup", [_item("a-1", "text one"), _item("a-1", "text two")]
    )
    with pytest.raises(InvalidTicketSetError, match="duplicate"):
        load_ticket_set(path)


def test_overlapping_ids_rejected(tmp_path: Path):
    audition = _write_set(tmp_path / "a.json", "a", [_item("x-1", "text one")])
    holdout = _write_set(tmp_path / "h.json", "h", [_item("x-1", "other text")])
    with pytest.raises(OverlappingTicketSetsError, match="ids"):
        load_fixture_sets(audition, holdout)


def test_overlapping_texts_rejected(tmp_path: Path):
    audition = _write_set(tmp_path / "a.json", "a", [_item("a-1", "same text")])
    holdout = _write_set(tmp_path / "h.json", "h", [_item("h-1", "same text")])
    with pytest.raises(OverlappingTicketSetsError, match="texts"):
        load_fixture_sets(audition, holdout)
