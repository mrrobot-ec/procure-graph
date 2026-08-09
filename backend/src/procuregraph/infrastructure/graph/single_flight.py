"""Single-flight per mission: one advisory lock around every invoke/resume.

The lock port is a protocol so the graph package stays adapter-free; the
composition root binds it to PostgreSQL with, per invocation, one transaction
executing `SELECT pg_try_advisory_xact_lock(:key)` and holding that transaction
open for the duration of the run (the xact lock releases on commit/rollback).
Tests bind an in-memory implementation.
"""

from __future__ import annotations

from contextlib import AbstractAsyncContextManager
from typing import Protocol
from uuid import UUID

from procuregraph.infrastructure.graph.errors import MissionBusyError

_SIGNED_64 = 2**63
_UNSIGNED_64 = 2**64


def advisory_lock_key(mission_id: str) -> int:
    """Fold the mission UUID into the signed bigint pg advisory locks take."""
    folded = (UUID(mission_id).int >> 64) ^ (UUID(mission_id).int & (_UNSIGNED_64 - 1))
    return folded - _UNSIGNED_64 if folded >= _SIGNED_64 else folded


class MissionLockPort(Protocol):
    """Acquire-or-refuse semantics for one mission key, scoped like a transaction."""

    def hold(self, key: int) -> AbstractAsyncContextManager[bool]:
        """Yield True when the lock was acquired; False means already held."""
        ...


class SingleFlight:
    """Refuses a second concurrent run of the same mission thread."""

    def __init__(self, locks: MissionLockPort) -> None:
        self._locks = locks

    def guard(self, mission_id: str) -> AbstractAsyncContextManager[bool]:
        return self._locks.hold(advisory_lock_key(mission_id))

    @staticmethod
    def refuse(mission_id: str) -> MissionBusyError:
        return MissionBusyError(mission_id)
