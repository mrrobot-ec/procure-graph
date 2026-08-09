"""Consumer-shaped transactional views for payment application services."""

from collections.abc import Callable
from typing import Protocol

from procuregraph.application.ports.agents_repository import AgentsRepository
from procuregraph.application.ports.attempts_repository import AttemptsRepository
from procuregraph.application.ports.credentials_repository import CredentialsRepository
from procuregraph.application.ports.grants_repository import GrantsRepository
from procuregraph.application.ports.ledger_repository import LedgerHeadRepository
from procuregraph.application.ports.mandates_repository import MandatesRepository
from procuregraph.application.ports.offers_repository import OffersRepository
from procuregraph.application.ports.pools_repository import PoolsRepository
from procuregraph.application.ports.proposals_repository import ProposalsRepository
from procuregraph.application.ports.provider_response_artifacts import (
    ProviderResponseArtifactsRepository,
)
from procuregraph.application.ports.rail_operations_repository import RailOperationsRepository
from procuregraph.application.ports.reconciliation_cases_repository import (
    ReconciliationCasesRepository,
)
from procuregraph.application.ports.tasks_repository import TasksRepository
from procuregraph.application.ports.unit_of_work import Transaction


class AuthorizeTransaction(Transaction, Protocol):
    agents: AgentsRepository
    grants: GrantsRepository
    ledger_head: LedgerHeadRepository
    mandates: MandatesRepository
    offers: OffersRepository
    pools: PoolsRepository
    proposals: ProposalsRepository
    tasks: TasksRepository


class ProposeTransaction(Transaction, Protocol):
    ledger_head: LedgerHeadRepository
    offers: OffersRepository
    pools: PoolsRepository
    proposals: ProposalsRepository
    tasks: TasksRepository


class BuyerProposalTransaction(Transaction, Protocol):
    mandates: MandatesRepository
    offers: OffersRepository
    pools: PoolsRepository
    proposals: ProposalsRepository
    tasks: TasksRepository


class PrepareRailTransaction(Transaction, Protocol):
    credentials: CredentialsRepository
    ledger_head: LedgerHeadRepository
    offers: OffersRepository
    proposals: ProposalsRepository
    rail_operations: RailOperationsRepository


class ExecutePaymentTransaction(Transaction, Protocol):
    attempts: AttemptsRepository
    ledger_head: LedgerHeadRepository
    offers: OffersRepository
    proposals: ProposalsRepository
    provider_response_artifacts: ProviderResponseArtifactsRepository
    rail_operations: RailOperationsRepository


class SettlementTransaction(Transaction, Protocol):
    attempts: AttemptsRepository
    credentials: CredentialsRepository
    grants: GrantsRepository
    ledger_head: LedgerHeadRepository
    offers: OffersRepository
    pools: PoolsRepository
    proposals: ProposalsRepository
    rail_operations: RailOperationsRepository


class ReconcileRailTransaction(Transaction, Protocol):
    attempts: AttemptsRepository
    credentials: CredentialsRepository
    grants: GrantsRepository
    ledger_head: LedgerHeadRepository
    offers: OffersRepository
    proposals: ProposalsRepository
    rail_operations: RailOperationsRepository
    reconciliation_cases: ReconciliationCasesRepository


AuthorizeTransactionFactory = Callable[[], AuthorizeTransaction]
ProposeTransactionFactory = Callable[[], ProposeTransaction]
BuyerProposalTransactionFactory = Callable[[], BuyerProposalTransaction]
PrepareRailTransactionFactory = Callable[[], PrepareRailTransaction]
ExecutePaymentTransactionFactory = Callable[[], ExecutePaymentTransaction]
SettlementTransactionFactory = Callable[[], SettlementTransaction]
ReconcileRailTransactionFactory = Callable[[], ReconcileRailTransaction]
