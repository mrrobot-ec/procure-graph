"""SQLAlchemy async UnitOfWork binding for the application persistence port."""

from __future__ import annotations

from types import TracebackType
from typing import Self

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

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
from procuregraph.infrastructure.db.agents_repository import SqlAgentsRepository
from procuregraph.infrastructure.db.attempts_repository import SqlAttemptsRepository
from procuregraph.infrastructure.db.auditions_repository import SqlAuditionsRepository
from procuregraph.infrastructure.db.credentials_repository import SqlCredentialsRepository
from procuregraph.infrastructure.db.grants_repository import SqlGrantsRepository
from procuregraph.infrastructure.db.ledger_head_repository import SqlLedgerHeadRepository
from procuregraph.infrastructure.db.mandates_repository import SqlMandatesRepository
from procuregraph.infrastructure.db.offers_repository import SqlOffersRepository
from procuregraph.infrastructure.db.outcome_verifications_repository import (
    SqlOutcomeVerificationsRepository,
)
from procuregraph.infrastructure.db.pools_repository import SqlPoolsRepository
from procuregraph.infrastructure.db.prompt_versions_repository import SqlPromptVersionsRepository
from procuregraph.infrastructure.db.proposals_repository import SqlProposalsRepository
from procuregraph.infrastructure.db.provider_response_artifacts_repository import (
    SqlProviderResponseArtifactsRepository,
)
from procuregraph.infrastructure.db.rail_operations_repository import SqlRailOperationsRepository
from procuregraph.infrastructure.db.reconciliation_cases_repository import (
    SqlReconciliationCasesRepository,
)
from procuregraph.infrastructure.db.tasks_repository import SqlTasksRepository


class SqlAlchemyUnitOfWork:
    """One explicit transaction shared by every intent repository."""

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

    _mandates: SqlMandatesRepository
    _proposals: SqlProposalsRepository
    _attempts: SqlAttemptsRepository
    _credentials: SqlCredentialsRepository
    _grants: SqlGrantsRepository
    _agents: SqlAgentsRepository

    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        lock_timeout_ms: int = 5_000,
        statement_timeout_ms: int = 30_000,
    ) -> None:
        self._sessions = sessions
        self._lock_timeout_ms = lock_timeout_ms
        self._statement_timeout_ms = statement_timeout_ms
        self._session: AsyncSession | None = None
        self._committed = False

    async def __aenter__(self) -> Self:
        session = self._sessions()
        self._session = session
        await session.begin()
        await session.execute(
            text("SELECT set_config('lock_timeout', :value, true)"),
            {"value": f"{self._lock_timeout_ms}ms"},
        )
        await session.execute(
            text("SELECT set_config('statement_timeout', :value, true)"),
            {"value": f"{self._statement_timeout_ms}ms"},
        )
        self._bind_repositories(session)
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        session = self._require_session()
        try:
            if not self._committed:
                await session.rollback()
        finally:
            await session.close()
            self._session = None

    async def commit(self) -> None:
        session = self._require_session()
        await self._mandates.flush()
        await self._agents.flush()
        await self._proposals.flush()
        await self._attempts.flush()
        await self._credentials.flush()
        await self._grants.flush()
        await session.commit()
        self._committed = True

    async def rollback(self) -> None:
        await self._require_session().rollback()

    def _require_session(self) -> AsyncSession:
        if self._session is None:
            raise RuntimeError("unit of work must be entered before use")
        return self._session

    def _bind_repositories(self, session: AsyncSession) -> None:
        self._mandates = SqlMandatesRepository(session)
        self.mandates = self._mandates
        self.pools = SqlPoolsRepository(session)
        self._proposals = SqlProposalsRepository(session)
        self.proposals = self._proposals
        self._attempts = SqlAttemptsRepository(session)
        self.attempts = self._attempts
        self._credentials = SqlCredentialsRepository(session)
        self.credentials = self._credentials
        self.offers = SqlOffersRepository(session)
        self.outcome_verifications = SqlOutcomeVerificationsRepository(session)
        self.auditions = SqlAuditionsRepository(session)
        self.tasks = SqlTasksRepository(session)
        self._grants = SqlGrantsRepository(session)
        self.grants = self._grants
        self._agents = SqlAgentsRepository(session)
        self.agents = self._agents
        self.prompt_versions = SqlPromptVersionsRepository(session)
        self.ledger_head = SqlLedgerHeadRepository(session)
        self.rail_operations = SqlRailOperationsRepository(session)
        self.reconciliation_cases = SqlReconciliationCasesRepository(session)
        self.provider_response_artifacts = SqlProviderResponseArtifactsRepository(session)


__all__ = ["SqlAlchemyUnitOfWork"]
