"""JournalEntry invariants: balanced legs, posting matrix, proposal linkage.

Includes the Hypothesis property suite required by design/07 §5: generated
VALID journals construct and balance; mutating any single invariant of a valid
journal raises its typed BudgetError; any fuzzed leg set balances or raises.
"""

import dataclasses
from collections.abc import Callable
from itertools import pairwise
from uuid import UUID

import pytest
from hypothesis import given
from hypothesis import strategies as st

from procuregraph.domain.budget.account import AccountKind
from procuregraph.domain.budget.errors import (
    BudgetError,
    InvalidJournalError,
    InvalidPostingError,
    NonPositiveAmountError,
    UnbalancedJournalError,
)
from procuregraph.domain.budget.journal import EntryDirection, JournalEntry, JournalLine
from procuregraph.domain.budget.postings import (
    POSTING_MATRIX,
    PROPOSAL_LINKED_REASONS,
    JournalReason,
)
from procuregraph.domain.shared.errors import DomainError
from procuregraph.domain.shared.ids import AccountId, PaymentId
from procuregraph.domain.shared.money import Money
from tests.unit.domain.budget.conftest import MISSION

PROPOSAL = PaymentId(UUID(int=0x77))


def usd(amount: int) -> Money:
    return Money(amount, "USD")


def line(
    kind: AccountKind, direction: EntryDirection, amount: int = 100, uid: int = 1
) -> JournalLine:
    return JournalLine(AccountId(UUID(int=uid)), kind, direction, usd(amount))


def reserve_entry(
    lines: tuple[JournalLine, ...],
    key: str = "k1",
    proposal_id: PaymentId | None = PROPOSAL,
    currency: str = "USD",
) -> JournalEntry:
    return JournalEntry(
        reason=JournalReason.RESERVE,
        idempotency_key=key,
        mission_id=MISSION,
        currency=currency,
        lines=lines,
        proposal_id=proposal_id,
    )


RESERVE_LEGS = (
    line(AccountKind.AVAILABLE, EntryDirection.DEBIT, uid=1),
    line(AccountKind.RESERVED, EntryDirection.CREDIT, uid=2),
)


class TestStructure:
    def test_valid_reserve_entry_constructs(self) -> None:
        entry = reserve_entry(RESERVE_LEGS)
        assert entry.reason is JournalReason.RESERVE
        assert len(entry.lines) == 2

    def test_empty_idempotency_key_is_rejected(self) -> None:
        with pytest.raises(InvalidJournalError):
            reserve_entry(RESERVE_LEGS, key="")

    def test_fewer_than_two_legs_is_rejected(self) -> None:
        with pytest.raises(InvalidJournalError):
            reserve_entry((line(AccountKind.AVAILABLE, EntryDirection.DEBIT),))

    def test_leg_currency_must_match_entry_currency(self) -> None:
        eur = Money(100, "EUR")
        legs = (
            JournalLine(AccountId(UUID(int=1)), AccountKind.AVAILABLE, EntryDirection.DEBIT, eur),
            JournalLine(AccountId(UUID(int=2)), AccountKind.RESERVED, EntryDirection.CREDIT, eur),
        )
        with pytest.raises(InvalidJournalError):
            reserve_entry(legs, currency="USD")

    def test_non_positive_leg_amount_is_rejected(self) -> None:
        with pytest.raises(NonPositiveAmountError):
            line(AccountKind.AVAILABLE, EntryDirection.DEBIT, amount=0)
        with pytest.raises(NonPositiveAmountError):
            line(AccountKind.AVAILABLE, EntryDirection.DEBIT, amount=-5)


class TestBalance:
    def test_unbalanced_legs_are_rejected(self) -> None:
        legs = (
            line(AccountKind.AVAILABLE, EntryDirection.DEBIT, amount=100, uid=1),
            line(AccountKind.RESERVED, EntryDirection.CREDIT, amount=99, uid=2),
        )
        with pytest.raises(UnbalancedJournalError) as exc:
            reserve_entry(legs)
        assert exc.value.debit_total_minor == 100
        assert exc.value.credit_total_minor == 99

    def test_multi_leg_entries_balance_in_total(self) -> None:
        legs = (
            line(AccountKind.AVAILABLE, EntryDirection.DEBIT, amount=100, uid=1),
            line(AccountKind.RESERVED, EntryDirection.CREDIT, amount=60, uid=2),
            line(AccountKind.RESERVED, EntryDirection.CREDIT, amount=40, uid=3),
        )
        assert len(reserve_entry(legs).lines) == 3


class TestPostingMatrix:
    def test_wrong_debit_kind_is_rejected(self) -> None:
        legs = (
            line(AccountKind.SPENT, EntryDirection.DEBIT, uid=1),
            line(AccountKind.RESERVED, EntryDirection.CREDIT, uid=2),
        )
        with pytest.raises(InvalidPostingError):
            reserve_entry(legs)

    def test_wrong_credit_kind_is_rejected(self) -> None:
        legs = (
            line(AccountKind.AVAILABLE, EntryDirection.DEBIT, uid=1),
            line(AccountKind.SPENT, EntryDirection.CREDIT, uid=2),
        )
        with pytest.raises(InvalidPostingError):
            reserve_entry(legs)

    def test_transfer_between_two_accounts_is_accepted(self) -> None:
        entry = JournalEntry(
            reason=JournalReason.TRANSFER,
            idempotency_key="t1",
            mission_id=MISSION,
            currency="USD",
            lines=(
                line(AccountKind.AVAILABLE, EntryDirection.DEBIT, uid=1),
                line(AccountKind.AVAILABLE, EntryDirection.CREDIT, uid=2),
            ),
        )
        assert entry.reason is JournalReason.TRANSFER

    def test_transfer_into_the_same_account_is_rejected(self) -> None:
        with pytest.raises(InvalidPostingError):
            JournalEntry(
                reason=JournalReason.TRANSFER,
                idempotency_key="t1",
                mission_id=MISSION,
                currency="USD",
                lines=(
                    line(AccountKind.AVAILABLE, EntryDirection.DEBIT, uid=1),
                    line(AccountKind.AVAILABLE, EntryDirection.CREDIT, uid=1),
                ),
            )


class TestProposalLinkage:
    def test_reserve_without_a_proposal_is_rejected(self) -> None:
        with pytest.raises(InvalidJournalError):
            reserve_entry(RESERVE_LEGS, proposal_id=None)

    def test_allocate_with_a_proposal_is_rejected(self) -> None:
        legs = (
            line(AccountKind.FUNDING, EntryDirection.DEBIT, uid=1),
            line(AccountKind.AVAILABLE, EntryDirection.CREDIT, uid=2),
        )
        with pytest.raises(InvalidJournalError):
            JournalEntry(
                reason=JournalReason.ALLOCATE,
                idempotency_key="a1",
                mission_id=MISSION,
                currency="USD",
                lines=legs,
                proposal_id=PROPOSAL,
            )

    def test_allocate_without_a_proposal_is_accepted(self) -> None:
        legs = (
            line(AccountKind.FUNDING, EntryDirection.DEBIT, uid=1),
            line(AccountKind.AVAILABLE, EntryDirection.CREDIT, uid=2),
        )
        entry = JournalEntry(
            reason=JournalReason.ALLOCATE,
            idempotency_key="a1",
            mission_id=MISSION,
            currency="USD",
            lines=legs,
        )
        assert entry.proposal_id is None


generated_lines = st.builds(
    lambda uid, kind, direction, amount: JournalLine(
        AccountId(UUID(int=uid)), kind, direction, usd(amount)
    ),
    uid=st.integers(min_value=1, max_value=4),
    kind=st.sampled_from(list(AccountKind)),
    direction=st.sampled_from(list(EntryDirection)),
    amount=st.integers(min_value=1, max_value=500),
)

_Spec = dict[str, object]


def _split(draw: st.DrawFn, total: int) -> list[int]:
    """Split total into 1..3 positive parts, Hypothesis choosing the cuts."""
    parts = draw(st.integers(min_value=1, max_value=min(3, total)))
    if parts == 1:
        return [total]
    cuts = sorted(
        draw(
            st.lists(
                st.integers(min_value=1, max_value=total - 1),
                min_size=parts - 1,
                max_size=parts - 1,
                unique=True,
            )
        )
    )
    return [after - before for before, after in pairwise([0, *cuts, total])]


def _legs(
    kind: AccountKind, direction: EntryDirection, amounts: list[int], base_uid: int
) -> list[JournalLine]:
    return [
        JournalLine(AccountId(UUID(int=base_uid + offset)), kind, direction, usd(amount))
        for offset, amount in enumerate(amounts)
    ]


@st.composite
def valid_entry_specs(draw: st.DrawFn) -> _Spec:
    """A constructor argument set that satisfies every journal invariant."""
    reason = draw(st.sampled_from(list(JournalReason)))
    posting = POSTING_MATRIX[reason]
    total = draw(st.integers(min_value=2, max_value=500))
    debit_legs = _legs(posting.debit_kind, EntryDirection.DEBIT, _split(draw, total), base_uid=1)
    credit_legs = _legs(
        posting.credit_kind, EntryDirection.CREDIT, _split(draw, total), base_uid=11
    )
    return {
        "reason": reason,
        "idempotency_key": "prop-key",
        "mission_id": MISSION,
        "currency": "USD",
        "lines": (*debit_legs, *credit_legs),
        "proposal_id": PROPOSAL if reason in PROPOSAL_LINKED_REASONS else None,
    }


def _first_line(spec: _Spec) -> tuple[JournalLine, tuple[JournalLine, ...]]:
    lines = spec["lines"]
    assert isinstance(lines, tuple)
    return lines[0], lines[1:]


def _unbalance_one_leg(spec: _Spec) -> tuple[_Spec, type[BudgetError]]:
    first, rest = _first_line(spec)
    bumped = dataclasses.replace(first, amount=usd(first.amount.amount_minor + 1))
    return {**spec, "lines": (bumped, *rest)}, UnbalancedJournalError


def _break_a_leg_kind(spec: _Spec) -> tuple[_Spec, type[BudgetError]]:
    first, rest = _first_line(spec)
    wrong = (
        AccountKind.SPENT if first.account_kind is not AccountKind.SPENT else AccountKind.FUNDING
    )
    return {
        **spec,
        "lines": (dataclasses.replace(first, account_kind=wrong), *rest),
    }, InvalidPostingError


def _flip_proposal_linkage(spec: _Spec) -> tuple[_Spec, type[BudgetError]]:
    flipped = None if spec["proposal_id"] is not None else PROPOSAL
    return {**spec, "proposal_id": flipped}, InvalidJournalError


def _erase_the_idempotency_key(spec: _Spec) -> tuple[_Spec, type[BudgetError]]:
    return {**spec, "idempotency_key": ""}, InvalidJournalError


def _mismatch_the_entry_currency(spec: _Spec) -> tuple[_Spec, type[BudgetError]]:
    return {**spec, "currency": "EUR"}, InvalidJournalError


MUTATIONS = (
    _unbalance_one_leg,
    _break_a_leg_kind,
    _flip_proposal_linkage,
    _erase_the_idempotency_key,
    _mismatch_the_entry_currency,
)


class TestJournalValidityProperties:
    @given(spec=valid_entry_specs())
    def test_generated_valid_journals_construct_and_balance(self, spec: _Spec) -> None:
        entry = JournalEntry(**spec)  # type: ignore[arg-type]  # spec values are the ctor types
        debit_total = sum(
            leg.amount.amount_minor for leg in entry.lines if leg.direction is EntryDirection.DEBIT
        )
        credit_total = sum(
            leg.amount.amount_minor for leg in entry.lines if leg.direction is EntryDirection.CREDIT
        )
        assert debit_total == credit_total
        assert debit_total > 0

    @given(spec=valid_entry_specs(), mutate=st.sampled_from(MUTATIONS))
    def test_mutating_one_invariant_of_a_valid_journal_raises_its_typed_error(
        self,
        spec: _Spec,
        mutate: Callable[[_Spec], tuple[_Spec, type[BudgetError]]],
    ) -> None:
        mutated, expected = mutate(spec)
        with pytest.raises(expected):
            JournalEntry(**mutated)  # type: ignore[arg-type]  # spec values are the ctor types


class TestJournalBalanceProperty:
    @given(
        reason=st.sampled_from(list(JournalReason)),
        lines=st.lists(generated_lines, min_size=0, max_size=6),
        with_proposal=st.booleans(),
    )
    def test_any_generated_leg_set_either_balances_or_raises(
        self, reason: JournalReason, lines: list[JournalLine], with_proposal: bool
    ) -> None:
        try:
            entry = JournalEntry(
                reason=reason,
                idempotency_key="prop-key",
                mission_id=MISSION,
                currency="USD",
                lines=tuple(lines),
                proposal_id=PROPOSAL if with_proposal else None,
            )
        except DomainError as error:
            assert isinstance(error, BudgetError)
            return
        debit_total = sum(
            legs.amount.amount_minor
            for legs in entry.lines
            if legs.direction is EntryDirection.DEBIT
        )
        credit_total = sum(
            legs.amount.amount_minor
            for legs in entry.lines
            if legs.direction is EntryDirection.CREDIT
        )
        assert debit_total == credit_total
        assert len(entry.lines) >= 2
        posting = POSTING_MATRIX[entry.reason]
        for leg in entry.lines:
            if leg.direction is EntryDirection.DEBIT:
                assert leg.account_kind is posting.debit_kind
            else:
                assert leg.account_kind is posting.credit_kind
