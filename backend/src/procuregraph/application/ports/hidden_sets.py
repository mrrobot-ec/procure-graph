"""HiddenSetPort: the buyer's own copy of the audition set and its answer key.

Blind audition means the AUDITOR grades. ProcureGraph holds the hidden sets
WITH their expected labels; providers receive tickets WITHOUT answers and
return predicted labels, which `run_audition` and `verify_outcome` grade under
the deterministic rubric (`domain/scoring/rubric.py`). No provider — mock or
real — can reach the key, which is what makes an audition blind.

The port is synchronous because the sets are process-local reference data, and
it raises on an unknown reference rather than returning an empty set: grading
against a silently empty key would report 0 bp for a provider that answered
perfectly.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from procuregraph.domain.shared.errors import DomainError


class UnknownHiddenSetError(DomainError):
    """Raised when a dataset reference names no set the buyer holds."""


@dataclass(frozen=True)
class HiddenTicket:
    """One unlabeled work item as it goes out to a provider."""

    id: str
    text: str


class HiddenSetPort(Protocol):
    """Serves the tickets to send and the answer key to grade them against."""

    def tickets(self, dataset_ref: str) -> tuple[HiddenTicket, ...]:
        """Return the set's tickets, stripped of their expected labels."""
        ...

    def answer_key(self, dataset_ref: str) -> Mapping[str, str]:
        """Return ticket id -> expected label for the same set."""
        ...
