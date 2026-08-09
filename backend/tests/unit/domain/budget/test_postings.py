"""The posting matrix is pinned verbatim to design/02 §5."""

from procuregraph.domain.budget.account import AccountKind
from procuregraph.domain.budget.postings import (
    POSTING_MATRIX,
    PROPOSAL_LINKED_REASONS,
    JournalReason,
    Posting,
)


def test_matrix_matches_design_02_section_5_exactly() -> None:
    assert dict(POSTING_MATRIX) == {
        JournalReason.ALLOCATE: Posting(AccountKind.FUNDING, AccountKind.AVAILABLE),
        JournalReason.RESERVE: Posting(AccountKind.AVAILABLE, AccountKind.RESERVED),
        JournalReason.COMMIT: Posting(AccountKind.RESERVED, AccountKind.SPENT),
        JournalReason.RELEASE: Posting(AccountKind.RESERVED, AccountKind.AVAILABLE),
        JournalReason.REFUND: Posting(AccountKind.SPENT, AccountKind.AVAILABLE),
        JournalReason.TRANSFER: Posting(AccountKind.AVAILABLE, AccountKind.AVAILABLE),
    }


def test_every_reason_has_a_posting() -> None:
    assert set(POSTING_MATRIX) == set(JournalReason)


def test_reasons_are_lowercase_strings_mirroring_the_db_check() -> None:
    assert [r.value for r in JournalReason] == [
        "allocate",
        "reserve",
        "commit",
        "release",
        "refund",
        "transfer",
    ]


def test_proposal_linked_reasons_mirror_the_db_check() -> None:
    assert {
        JournalReason.RESERVE,
        JournalReason.COMMIT,
        JournalReason.RELEASE,
        JournalReason.REFUND,
    } == PROPOSAL_LINKED_REASONS
