"""The round-10 global lock order, as an assertable contract.

Every use case that takes row locks must acquire them in non-decreasing rank:
mission → grant/agent authority → proposal → accounts (by UUID) → attempt /
credential / rail operation → ledger head (design/02 §7). Acquiring out of
order is what makes two concurrent sagas deadlock, so the order is expressed
here once and asserted by the recording fake in the unit suite.
"""

from __future__ import annotations

from enum import IntEnum
from itertools import pairwise


class LockRank(IntEnum):
    """Rank of each lockable row class; lower ranks are acquired first."""

    MISSION = 1
    GRANT = 2
    PROPOSAL = 3
    ACCOUNTS = 4
    ATTEMPT = 5
    CREDENTIAL = 5
    RAIL_OPERATION = 5
    LEDGER_HEAD = 6


class LockOrderViolationError(AssertionError):
    """A use case acquired a lower-ranked lock after a higher-ranked one."""


def assert_lock_order(acquisitions: tuple[LockRank, ...]) -> None:
    """Raise when an acquisition sequence descends in rank."""
    for previous, current in pairwise(acquisitions):
        if current < previous:
            raise LockOrderViolationError(
                f"lock order violated: {current.name} (rank {current}) acquired after "
                f"{previous.name} (rank {previous})"
            )
