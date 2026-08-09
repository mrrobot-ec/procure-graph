"""JournalEntry value object: balanced double-entry legs conforming to the posting matrix."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from procuregraph.domain.budget.account import AccountKind
from procuregraph.domain.budget.errors import (
    InvalidJournalError,
    InvalidPostingError,
    NonPositiveAmountError,
    UnbalancedJournalError,
)
from procuregraph.domain.budget.postings import (
    POSTING_MATRIX,
    PROPOSAL_LINKED_REASONS,
    JournalReason,
)
from procuregraph.domain.shared.ids import AccountId, MissionId, PaymentId
from procuregraph.domain.shared.money import Money

MINIMUM_LINES = 2


class EntryDirection(StrEnum):
    DEBIT = "debit"
    CREDIT = "credit"


@dataclass(frozen=True)
class JournalLine:
    """One leg of a journal entry, posted against a known account kind."""

    account_id: AccountId
    account_kind: AccountKind
    direction: EntryDirection
    amount: Money

    def __post_init__(self) -> None:
        if not self.amount.is_positive:
            raise NonPositiveAmountError(self.amount.amount_minor)


@dataclass(frozen=True)
class JournalEntry:
    """A balanced set of journal legs for one reason.

    Invariant: ≥2 legs, single currency, Σdebits == Σcredits, every leg conforms
    to the posting matrix for the reason, and proposal linkage matches the reason.
    """

    reason: JournalReason
    idempotency_key: str
    mission_id: MissionId
    currency: str
    lines: tuple[JournalLine, ...]
    proposal_id: PaymentId | None = None

    def __post_init__(self) -> None:
        _require_structure(self)
        _require_single_currency(self)
        _require_balanced(self.lines)
        _require_posting_matrix(self.reason, self.lines)
        _require_proposal_linkage(self.reason, self.proposal_id)


def _require_structure(entry: JournalEntry) -> None:
    if not entry.idempotency_key:
        raise InvalidJournalError("journal entries require a non-empty idempotency key")
    if len(entry.lines) < MINIMUM_LINES:
        raise InvalidJournalError(f"journal entries require at least {MINIMUM_LINES} legs")


def _require_single_currency(entry: JournalEntry) -> None:
    for line in entry.lines:
        if line.amount.currency != entry.currency:
            raise InvalidJournalError(
                f"leg currency {line.amount.currency!r} differs from entry {entry.currency!r}"
            )


def _require_balanced(lines: tuple[JournalLine, ...]) -> None:
    debit_total = sum(
        line.amount.amount_minor for line in lines if line.direction is EntryDirection.DEBIT
    )
    credit_total = sum(
        line.amount.amount_minor for line in lines if line.direction is EntryDirection.CREDIT
    )
    if debit_total != credit_total:
        raise UnbalancedJournalError(debit_total, credit_total)


def _require_posting_matrix(reason: JournalReason, lines: tuple[JournalLine, ...]) -> None:
    posting = POSTING_MATRIX[reason]
    for line in lines:
        expected = (
            posting.debit_kind if line.direction is EntryDirection.DEBIT else posting.credit_kind
        )
        if line.account_kind is not expected:
            raise InvalidPostingError(
                f"{reason} must {line.direction} a {expected} account, got {line.account_kind}"
            )
    if reason is JournalReason.TRANSFER:
        _require_distinct_transfer_accounts(lines)


def _require_distinct_transfer_accounts(lines: tuple[JournalLine, ...]) -> None:
    debited = {line.account_id for line in lines if line.direction is EntryDirection.DEBIT}
    credited = {line.account_id for line in lines if line.direction is EntryDirection.CREDIT}
    if debited & credited:
        raise InvalidPostingError("transfer must move between two different accounts")


def _require_proposal_linkage(reason: JournalReason, proposal_id: PaymentId | None) -> None:
    if (reason in PROPOSAL_LINKED_REASONS) != (proposal_id is not None):
        raise InvalidJournalError(f"reason {reason} and proposal linkage are inconsistent")
