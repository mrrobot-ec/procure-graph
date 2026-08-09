"""lock_order: the global acquisition contract (design/02 §7; wave-2 finding 23)."""

import pytest

from procuregraph.application.payment.lock_order import (
    LockOrderViolationError,
    LockRank,
    assert_lock_order,
)


def test_the_canonical_order_is_accepted():
    assert_lock_order(
        (
            LockRank.MISSION,
            LockRank.GRANT,
            LockRank.PROPOSAL,
            LockRank.ACCOUNTS,
            LockRank.ATTEMPT,
            LockRank.LEDGER_HEAD,
        )
    )


def test_an_empty_or_single_sequence_is_trivially_ordered():
    assert_lock_order(())
    assert_lock_order((LockRank.PROPOSAL,))


def test_repeated_equal_ranks_are_allowed():
    assert_lock_order((LockRank.ATTEMPT, LockRank.CREDENTIAL, LockRank.RAIL_OPERATION))


@pytest.mark.parametrize(
    "sequence",
    [
        (LockRank.PROPOSAL, LockRank.GRANT),
        (LockRank.ATTEMPT, LockRank.ACCOUNTS),
        (LockRank.LEDGER_HEAD, LockRank.MISSION),
    ],
)
def test_any_descent_is_rejected(sequence: tuple[LockRank, ...]):
    with pytest.raises(LockOrderViolationError, match="lock order violated"):
        assert_lock_order(sequence)
