"""Composition-wide unit of work; use cases should prefer consumer-shaped views."""

from __future__ import annotations

from collections.abc import Callable
from types import TracebackType
from typing import Protocol, Self

from procuregraph.application.ports.agents_repository import AgentsRepository
from procuregraph.application.ports.attempts_repository import AttemptsRepository
from procuregraph.application.ports.auditions_repository import AuditionsRepository
from procuregraph.application.ports.credentials_repository import CredentialsRepository
from procuregraph.application.ports.grants_repository import GrantsRepository
from procuregraph.application.ports.ledger_repository import LedgerHeadRepository
from procuregraph.application.ports.mandates_repository import MandatesRepository
from procuregraph.application.ports.offers_repository import OffersRepository
from procuregraph.application.ports.outcome_verifications_repository import (
    OutcomeVerificationsRepository,
)
from procuregraph.application.ports.pools_repository import PoolsRepository
from procuregraph.application.ports.prompt_versions_repository import PromptVersionsRepository
from procuregraph.application.ports.proposals_repository import ProposalsRepository
from procuregraph.application.ports.provider_response_artifacts import (
    ProviderResponseArtifactsRepository,
)
from procuregraph.application.ports.rail_operations_repository import RailOperationsRepository
from procuregraph.application.ports.reconciliation_cases_repository import (
    ReconciliationCasesRepository,
)
from procuregraph.application.ports.tasks_repository import TasksRepository


class Transaction(Protocol):
    async def __aenter__(self) -> Self: ...

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None: ...

    async def commit(self) -> None: ...

    async def rollback(self) -> None: ...


class UnitOfWork(Transaction, Protocol):
    mandates: MandatesRepository
    pools: PoolsRepository
    proposals: ProposalsRepository
    attempts: AttemptsRepository
    credentials: CredentialsRepository
    offers: OffersRepository
    outcome_verifications: OutcomeVerificationsRepository
    auditions: AuditionsRepository
    tasks: TasksRepository
    grants: GrantsRepository
    agents: AgentsRepository
    prompt_versions: PromptVersionsRepository
    ledger_head: LedgerHeadRepository
    rail_operations: RailOperationsRepository
    reconciliation_cases: ReconciliationCasesRepository
    provider_response_artifacts: ProviderResponseArtifactsRepository


UnitOfWorkFactory = Callable[[], UnitOfWork]
