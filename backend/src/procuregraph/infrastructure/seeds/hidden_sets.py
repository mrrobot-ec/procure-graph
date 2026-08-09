"""FileHiddenSets: the buyer's canonical hidden sets, loaded from backend/fixtures.

These files are the answer key. They ship with the BACKEND image and are never
served to a provider — `tickets()` strips the expected labels, `answer_key()`
is only ever read by the grading use cases. Keeping them here (rather than in
providers-mock, where an earlier revision kept them) is what makes the audition
blind: the graded party cannot see the marking scheme.

The two sets must be disjoint (product spec §4: "The audition set is disjoint
from the final verification holdout"); that is enforced at load time, so a
fixture edit that leaks holdout tickets into the audition fails at boot rather
than quietly inflating a verified quality figure.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType
from typing import Final

from procuregraph.application.ports.hidden_sets import HiddenTicket, UnknownHiddenSetError
from procuregraph.domain.shared.errors import DomainError

# backend/src/procuregraph/infrastructure/seeds/hidden_sets.py -> backend/
_BACKEND_ROOT: Final = Path(__file__).resolve().parents[4]

# Installed non-editable (the container image), the source tree is gone and the
# path walk lands in site-packages; the runtime tells us where the data lives.
FIXTURES_DIR: Final = Path(os.environ.get("HIDDEN_SETS_DIR") or _BACKEND_ROOT / "fixtures")
AUDITION_SET_PATH: Final = FIXTURES_DIR / "audition_set.json"
HOLDOUT_SET_PATH: Final = FIXTURES_DIR / "holdout_set.json"

LABELS: Final[frozenset[str]] = frozenset({"account", "billing", "bug", "refund", "shipping"})


class InvalidHiddenSetError(DomainError):
    """A fixture file violates the hidden-set contract (labels, ids, overlap)."""


class HiddenSet:
    """One loaded set: its tickets and the answer key they are graded against."""

    def __init__(
        self, set_id: str, tickets: tuple[HiddenTicket, ...], key: Mapping[str, str]
    ) -> None:
        self.set_id = set_id
        self.tickets = tickets
        self.answer_key = key


def load_hidden_set(path: Path) -> HiddenSet:
    """Load and validate one hidden-set file."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    items = raw["items"]
    tickets = tuple(HiddenTicket(id=item["id"], text=item["text"]) for item in items)
    key = {item["id"]: item["expected_label"] for item in items}
    if len(key) != len(tickets):
        raise InvalidHiddenSetError(f"{path.name}: duplicate ticket ids")
    unknown = sorted({label for label in key.values() if label not in LABELS})
    if unknown:
        raise InvalidHiddenSetError(f"{path.name}: unknown expected labels {unknown}")
    return HiddenSet(str(raw["set_id"]), tickets, MappingProxyType(key))


class FileHiddenSets:
    """HiddenSetPort over the checked-in fixture files, keyed by their set_id."""

    def __init__(self, sets: tuple[HiddenSet, ...]) -> None:
        self._by_ref = {hidden.set_id: hidden for hidden in sets}
        if len(self._by_ref) != len(sets):
            raise InvalidHiddenSetError("two hidden sets share one set_id")
        by_text: dict[str, str] = {}
        for hidden in sets:
            for ticket in hidden.tickets:
                previous = by_text.setdefault(ticket.text, hidden.set_id)
                if previous != hidden.set_id:
                    raise InvalidHiddenSetError(
                        f"sets {previous} and {hidden.set_id} share ticket text {ticket.text!r}"
                    )

    @classmethod
    def from_fixtures(
        cls,
        audition_path: Path = AUDITION_SET_PATH,
        holdout_path: Path = HOLDOUT_SET_PATH,
    ) -> FileHiddenSets:
        """Load both shipped sets and enforce their disjointness."""
        return cls((load_hidden_set(audition_path), load_hidden_set(holdout_path)))

    def _get(self, dataset_ref: str) -> HiddenSet:
        hidden = self._by_ref.get(dataset_ref)
        if hidden is None:
            raise UnknownHiddenSetError(
                f"no hidden set {dataset_ref!r}; known: {sorted(self._by_ref)}"
            )
        return hidden

    def tickets(self, dataset_ref: str) -> tuple[HiddenTicket, ...]:
        """The tickets to send — expected labels are not part of this shape."""
        return self._get(dataset_ref).tickets

    def answer_key(self, dataset_ref: str) -> Mapping[str, str]:
        """The expected labels, read only by the grading use cases."""
        return self._get(dataset_ref).answer_key


__all__ = [
    "AUDITION_SET_PATH",
    "FIXTURES_DIR",
    "HOLDOUT_SET_PATH",
    "FileHiddenSets",
    "HiddenSet",
    "InvalidHiddenSetError",
    "load_hidden_set",
]
