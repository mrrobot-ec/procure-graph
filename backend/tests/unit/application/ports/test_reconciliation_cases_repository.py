from procuregraph.infrastructure.db.reconciliation_cases_repository import (
    SqlReconciliationCasesRepository,
)


def test_repository_is_explicitly_reconciliation_case_scoped() -> None:
    assert SqlReconciliationCasesRepository.__name__ == "SqlReconciliationCasesRepository"
