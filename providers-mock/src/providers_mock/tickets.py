"""Ticket vocabulary and the mock's own sample corpora.

The buyer submits the tickets it wants processed; a provider never holds the
hidden set and never holds an answer key (see `classification`). What lives in
`fixtures/` is the mock's unlabeled regression corpus — multilingual sample
tickets its own tests replay through the classifier. Neither file carries an
expected label, so nothing here can be used to grade an audition.

The two corpora MUST stay disjoint (product spec: "The audition set is disjoint
from the final verification holdout") — `load_fixture_sets` enforces it at load
time and the fixture layout (two separate files) makes the split reviewable.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

LABELS: tuple[str, ...] = ("account", "billing", "bug", "refund", "shipping")

# Installed non-editable (the container image), the source tree is gone and the
# path walk lands in site-packages; the runtime tells us where the data lives.
FIXTURES_DIR = Path(
    os.environ.get("PROVIDERS_MOCK_FIXTURES_DIR")
    or Path(__file__).resolve().parents[2] / "fixtures"
)
AUDITION_SET_PATH = FIXTURES_DIR / "audition_set.json"
HOLDOUT_SET_PATH = FIXTURES_DIR / "holdout_set.json"


class InvalidTicketSetError(ValueError):
    """A corpus file violates the ticket-set contract (duplicate ids, stray labels)."""


class OverlappingTicketSetsError(ValueError):
    """The two sample corpora share a ticket id or ticket text."""


@dataclass(frozen=True)
class Ticket:
    """An unlabeled work item as submitted by a buyer."""

    id: str
    text: str


@dataclass(frozen=True)
class SampleTicket:
    """A corpus item: multilingual ticket text and the language it is written in."""

    id: str
    language: str
    text: str


@dataclass(frozen=True)
class TicketSet:
    """An immutable, id-unique collection of unlabeled sample tickets."""

    set_id: str
    items: tuple[SampleTicket, ...]


def load_ticket_set(path: Path) -> TicketSet:
    """Load and validate one corpus file; raises InvalidTicketSetError on contract breaks."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    entries = raw["items"]
    for entry in entries:
        if "expected_label" in entry:
            raise InvalidTicketSetError(
                f"{path.name}: ticket {entry['id']} carries an expected_label; "
                "providers hold no answer key (the buyer grades the audition)"
            )
    items = tuple(
        SampleTicket(id=entry["id"], language=entry["language"], text=entry["text"])
        for entry in entries
    )
    if len({item.id for item in items}) != len(items):
        raise InvalidTicketSetError(f"{path.name}: duplicate ticket ids")
    return TicketSet(set_id=raw["set_id"], items=items)


def load_fixture_sets(
    audition_path: Path = AUDITION_SET_PATH,
    holdout_path: Path = HOLDOUT_SET_PATH,
) -> tuple[TicketSet, TicketSet]:
    """Load (audition, holdout) samples and enforce their disjointness invariant."""
    audition = load_ticket_set(audition_path)
    holdout = load_ticket_set(holdout_path)
    shared_ids = {i.id for i in audition.items} & {i.id for i in holdout.items}
    if shared_ids:
        raise OverlappingTicketSetsError(f"shared ticket ids: {sorted(shared_ids)}")
    shared_texts = {i.text for i in audition.items} & {i.text for i in holdout.items}
    if shared_texts:
        raise OverlappingTicketSetsError(f"shared ticket texts: {sorted(shared_texts)}")
    return audition, holdout
