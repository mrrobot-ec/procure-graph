"""Deterministic content digests for payment records and approvals."""

from __future__ import annotations

import hashlib

from procuregraph.domain.evidence.hashing import JsonValue, canonical_json
from procuregraph.domain.shared.money import Money


def merchant_amount_digest(merchant_id: str, amount: Money) -> str:
    """The digest a human approval must carry: it pins merchant AND amount."""
    return request_digest(
        {
            "merchant_id": merchant_id,
            "amount_minor": amount.amount_minor,
            "currency": amount.currency,
        }
    )


def request_digest(payload: dict[str, JsonValue]) -> str:
    """sha256 over canonical JSON — the request fingerprint on rail operations."""
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()
