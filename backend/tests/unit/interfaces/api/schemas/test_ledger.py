"""Ledger schema sequence constraints."""

import pytest
from pydantic import ValidationError

from procuregraph.interfaces.api.schemas.ledger import LedgerEventPageResponse


def test_next_sequence_must_be_positive() -> None:
    with pytest.raises(ValidationError):
        LedgerEventPageResponse(events=(), next_seq=0)
