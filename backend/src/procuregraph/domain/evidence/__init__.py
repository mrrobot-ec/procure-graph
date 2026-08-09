"""Evidence ledger: append-only, hash-chained mission history."""

from procuregraph.domain.evidence.envelope import HASH_VERSION, EventDraft, EventEnvelope
from procuregraph.domain.evidence.errors import (
    CanonicalizationError,
    ChainTamperedError,
    EvidenceError,
    InvalidEnvelopeError,
)
from procuregraph.domain.evidence.hashing import canonical_json, hash_envelope
from procuregraph.domain.evidence.ledger import (
    ChainedEvent,
    LedgerHead,
    append,
    verify_chain,
)

__all__ = [
    "HASH_VERSION",
    "CanonicalizationError",
    "ChainTamperedError",
    "ChainedEvent",
    "EventDraft",
    "EventEnvelope",
    "EvidenceError",
    "InvalidEnvelopeError",
    "LedgerHead",
    "append",
    "canonical_json",
    "hash_envelope",
    "verify_chain",
]
