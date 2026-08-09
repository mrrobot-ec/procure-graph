"""Evidence errors form a typed hierarchy under DomainError."""

import pytest

from procuregraph.domain.evidence.errors import (
    CanonicalizationError,
    ChainTamperedError,
    EvidenceError,
    InvalidEnvelopeError,
)
from procuregraph.domain.shared.errors import DomainError


@pytest.mark.parametrize(
    "error",
    [
        CanonicalizationError("bad"),
        InvalidEnvelopeError("bad"),
        ChainTamperedError(3, "gap"),
    ],
)
def test_every_evidence_error_is_a_domain_error(error: EvidenceError) -> None:
    assert isinstance(error, EvidenceError)
    assert isinstance(error, DomainError)


def test_chain_tampered_carries_the_break_position() -> None:
    error = ChainTamperedError(3, "expected seq 3")
    assert (error.seq, error.problem) == (3, "expected seq 3")
