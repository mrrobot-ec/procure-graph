"""Process-local atomic replay claims for explicitly opted-in test runs."""

from __future__ import annotations

from dataclasses import dataclass

from .port import CachedReply, ClaimResult, ClaimStatus


@dataclass(frozen=True)
class _InProgressRecord:
    request_hash: str


@dataclass(frozen=True)
class _CompletedRecord:
    request_hash: str
    reply: CachedReply


_Record = _InProgressRecord | _CompletedRecord


class InMemoryReplayStore:
    """Dict-backed first-writer-wins store for one event loop."""

    def __init__(self) -> None:
        self._records: dict[tuple[str, str], _Record] = {}

    async def claim(self, scope: str, payment_id: str, request_hash: str) -> ClaimResult:
        """Atomically claim an unseen id or report the current record."""
        key = (scope, payment_id)
        candidate = _InProgressRecord(request_hash)
        winner = self._records.setdefault(key, candidate)
        if winner is candidate:
            return ClaimResult(ClaimStatus.CLAIMED)
        if winner.request_hash != request_hash:
            return ClaimResult(ClaimStatus.CONFLICT)
        if isinstance(winner, _InProgressRecord):
            return ClaimResult(ClaimStatus.IN_PROGRESS)
        return ClaimResult(ClaimStatus.COMPLETED, winner.reply)

    async def finalize(
        self, scope: str, payment_id: str, request_hash: str, reply: CachedReply
    ) -> bool:
        """CAS the matching in-progress claim to completed."""
        key = (scope, payment_id)
        winner = self._records.get(key)
        if not isinstance(winner, _InProgressRecord) or winner.request_hash != request_hash:
            return False
        self._records[key] = _CompletedRecord(request_hash, reply)
        return True

    async def release(self, scope: str, payment_id: str, request_hash: str) -> bool:
        """Release only the matching in-progress claim."""
        key = (scope, payment_id)
        winner = self._records.get(key)
        if not isinstance(winner, _InProgressRecord) or winner.request_hash != request_hash:
            return False
        del self._records[key]
        return True
