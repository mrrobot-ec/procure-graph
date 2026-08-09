"""Ledger query read-model vocabulary."""

from uuid import UUID

from procuregraph.application.ports.ledger_queries import (
    JournalReadModel,
    LedgerSummaryReadModel,
    ReconciliationReadModel,
)
from procuregraph.domain.shared.ids import MissionId


def test_summary_keeps_journal_money_in_integer_minor_units() -> None:
    summary = LedgerSummaryReadModel(
        MissionId(UUID(int=1)),
        True,
        ReconciliationReadModel(1, 0, 0),
        JournalReadModel(2_000, 1_200, 1_200, 0),
    )
    assert summary.journal.committed_minor == 1_200
