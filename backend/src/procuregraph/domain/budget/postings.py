"""The design/02 §5 posting matrix as data: (debit kind, credit kind) per reason."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import Final

from procuregraph.domain.budget.account import AccountKind


class JournalReason(StrEnum):
    ALLOCATE = "allocate"
    RESERVE = "reserve"
    COMMIT = "commit"
    RELEASE = "release"
    REFUND = "refund"
    TRANSFER = "transfer"


@dataclass(frozen=True)
class Posting:
    """The account kinds a reason is allowed to debit and credit."""

    debit_kind: AccountKind
    credit_kind: AccountKind


POSTING_MATRIX: Final = MappingProxyType(
    {
        JournalReason.ALLOCATE: Posting(AccountKind.FUNDING, AccountKind.AVAILABLE),
        JournalReason.RESERVE: Posting(AccountKind.AVAILABLE, AccountKind.RESERVED),
        JournalReason.COMMIT: Posting(AccountKind.RESERVED, AccountKind.SPENT),
        JournalReason.RELEASE: Posting(AccountKind.RESERVED, AccountKind.AVAILABLE),
        JournalReason.REFUND: Posting(AccountKind.SPENT, AccountKind.AVAILABLE),
        JournalReason.TRANSFER: Posting(AccountKind.AVAILABLE, AccountKind.AVAILABLE),
    }
)

PROPOSAL_LINKED_REASONS: Final = frozenset(
    {JournalReason.RESERVE, JournalReason.COMMIT, JournalReason.RELEASE, JournalReason.REFUND}
)
