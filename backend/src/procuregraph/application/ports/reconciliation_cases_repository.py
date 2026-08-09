from typing import Protocol

from procuregraph.application.ports.reconciliation_cases import ReconciliationCase
from procuregraph.domain.shared.ids import AttemptId


class ReconciliationCasesRepository(Protocol):
    async def open(self, case: ReconciliationCase) -> None: ...

    async def for_attempt(self, attempt_id: AttemptId) -> ReconciliationCase | None: ...
