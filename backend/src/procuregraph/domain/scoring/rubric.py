"""The blind-audition grading rubric: labels in, basis points out.

Product spec §4: every provider processes the SAME hidden set "under the same
deterministic rubric". The buyer owns the rubric — a provider returns labels
and nothing else, so a score can never be self-reported. This module is that
rubric, and it is pure: no clock, no IO, no provider identity.

`quality_bp = round(10000 * correct / total)`, rounded half-up so the value is
independent of the platform's float behavior. A ticket the provider did not
answer, or answered outside the label vocabulary, counts as wrong: silence is
not partial credit.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from procuregraph.domain.shared.errors import DomainError
from procuregraph.domain.shared.quality import BasisPoints

_BP_SCALE = 10_000


class EmptyAnswerKeyError(DomainError):
    """Raised when grading is attempted with no expected labels at all."""


@dataclass(frozen=True)
class GradedLabels:
    """One graded audition: the score and the counts it was derived from."""

    quality: BasisPoints
    correct: int
    total: int

    @property
    def wrong(self) -> int:
        return self.total - self.correct


def grade_labels(answer_key: Mapping[str, str], predicted: Mapping[str, str]) -> GradedLabels:
    """Grade predicted labels against the hidden set's expected labels."""
    total = len(answer_key)
    if total == 0:
        raise EmptyAnswerKeyError("cannot grade an audition against an empty answer key")
    correct = sum(
        1 for ticket_id, expected in answer_key.items() if predicted.get(ticket_id) == expected
    )
    # Half-up on integers: no float ever touches a recorded quality figure.
    quality = (2 * _BP_SCALE * correct + total) // (2 * total)
    return GradedLabels(quality=BasisPoints(quality), correct=correct, total=total)


__all__ = ["EmptyAnswerKeyError", "GradedLabels", "grade_labels"]
