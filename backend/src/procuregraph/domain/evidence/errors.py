"""Typed errors raised by the evidence ledger."""

from __future__ import annotations

from procuregraph.domain.shared.errors import DomainError


class EvidenceError(DomainError):
    """Base class for every evidence-package error."""


class CanonicalizationError(EvidenceError):
    """Raised when a payload cannot be canonicalized deterministically."""


class InvalidEnvelopeError(EvidenceError):
    """Raised when an event envelope violates its structural invariants."""


class ChainTamperedError(EvidenceError):
    """Raised when hash-chain verification detects a broken or mutated chain."""

    def __init__(self, seq: int, problem: str) -> None:
        super().__init__(f"ledger chain broken at seq {seq}: {problem}")
        self.seq = seq
        self.problem = problem
