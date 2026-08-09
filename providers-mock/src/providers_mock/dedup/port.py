"""Atomic replay-claim port for x402 payment-identifier deduplication."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol


@dataclass(frozen=True)
class CachedReply:
    """One externally effective HTTP reply cached after successful execution."""

    body: Mapping[str, object]
    payment_response_header: str
    status_code: int = 200


class ClaimStatus(StrEnum):
    """Observable result of atomically claiming one scoped payment identifier."""

    CLAIMED = "claimed"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    CONFLICT = "conflict"


@dataclass(frozen=True)
class ClaimResult:
    """Claim state plus the cached reply when the winner already completed."""

    status: ClaimStatus
    reply: CachedReply | None = None


class ReplayStore(Protocol):
    """Port for first-writer-wins payment execution claims.

    Invariant: one (scope, payment id) has one request hash and at most one
    completed reply; only the in-progress winner may finalize or release it.
    """

    async def claim(self, scope: str, payment_id: str, request_hash: str) -> ClaimResult:
        """Atomically claim an unseen id or report the existing winner's state."""
        ...

    async def finalize(
        self, scope: str, payment_id: str, request_hash: str, reply: CachedReply
    ) -> bool:
        """CAS the matching in-progress claim to completed with its reply."""
        ...

    async def release(self, scope: str, payment_id: str, request_hash: str) -> bool:
        """Delete the matching in-progress claim so a failed attempt can retry."""
        ...
