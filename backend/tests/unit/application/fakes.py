"""Hand-rolled fakes (Cosmic-Python style): in-memory UoW, dict repos, fake ports.

Every rail-port call and every commit lands in Stores.call_log so tests can
assert claim-before-act ordering and zero-rail-call security effects.
"""

import dataclasses
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from types import TracebackType
from typing import Self
from uuid import UUID

from procuregraph.application.payment.lock_order import LockRank
from procuregraph.application.ports.audition_runner import (
    AuditionLabels,
    AuditionRun,
    InvocationFailure,
)
from procuregraph.application.ports.card_authorization import CardAuthorizationRequest
from procuregraph.application.ports.card_issuance import IssueCardRequest, IssuedCard
from procuregraph.application.ports.card_rollback import (
    CardRollbackQuery,
    CardRollbackRequest,
    CardRollbackResult,
    CardRollbackState,
)
from procuregraph.application.ports.card_transactions_query import (
    CardAuthStatus,
    CardTransaction,
)
from procuregraph.application.ports.hidden_sets import HiddenTicket
from procuregraph.application.ports.merchant_auth_simulator import AuthorizationResult
from procuregraph.application.ports.outcome_verifications_repository import (
    OutcomeVerificationRecord,
)
from procuregraph.application.ports.prompt_generator import CandidateSections, PromptSpec
from procuregraph.application.ports.provider_doc_normalizer import ProviderNormalization
from procuregraph.application.ports.provider_evidence_queries import (
    ProviderEvidenceCandidateSet,
    ReusableEvidenceQuery,
)
from procuregraph.application.ports.provider_response_artifacts import ProviderResponseArtifact
from procuregraph.application.ports.rain_webhook_verifier import WebhookEvent
from procuregraph.application.ports.records import (
    AuditionEvidence,
    EvalReport,
    GrantReservation,
    PolicyEvaluation,
    ProcurementTask,
    ProviderOffer,
    RailOperation,
    RailOperationStatus,
    RailOperationType,
    ReconciliationCase,
    TaskKind,
    TaskStatus,
)
from procuregraph.application.ports.x402_payment import (
    PaymentFailure,
    PaymentRequest,
    Receipt,
)
from procuregraph.application.ports.x402_status import SettlementReport, SettlementStatus
from procuregraph.domain.agents.definition import AgentDefinition
from procuregraph.domain.agents.grant import SpendGrant
from procuregraph.domain.agents.prompt_version import PromptVersion
from procuregraph.domain.budget.account import Account
from procuregraph.domain.budget.journal import JournalEntry
from procuregraph.domain.budget.pool import BudgetPool
from procuregraph.domain.evidence.envelope import EventDraft
from procuregraph.domain.evidence.hashing import JsonValue
from procuregraph.domain.evidence.ledger import ChainedEvent, LedgerHead, append
from procuregraph.domain.mandate.mandate import Mandate
from procuregraph.domain.payment.attempt import PaymentAttempt
from procuregraph.domain.payment.credential import Credential, CredentialState
from procuregraph.domain.payment.proposal import PaymentProposal
from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.shared.events import DomainEvent
from procuregraph.domain.shared.ids import (
    AgentId,
    AttemptId,
    GrantId,
    MissionId,
    OfferId,
    PaymentId,
    PoolId,
    PromptVersionId,
    ProviderId,
    TaskId,
)
from procuregraph.domain.shared.money import USD, Money

FIXED_INSTANT = datetime(2026, 8, 4, 12, 0, 0, tzinfo=UTC)


class Stores:
    """Shared in-memory state across FakeUoW instances (one 'database')."""

    def __init__(self) -> None:
        self.mandates: dict[MissionId, Mandate] = {}
        self.funding_accounts: dict[MissionId, Account] = {}
        self.pools: dict[PoolId, BudgetPool] = {}
        self.journals: list[JournalEntry] = []
        self.proposals: dict[PaymentId, PaymentProposal] = {}
        self.evaluations: list[PolicyEvaluation] = []
        self.attempts: dict[AttemptId, PaymentAttempt] = {}
        self.credentials: dict[PaymentId, Credential] = {}
        self.offers: dict[OfferId, ProviderOffer] = {}
        self.selected_offer: dict[MissionId, OfferId] = {}
        self.selection_breakdowns: dict[MissionId, dict[str, JsonValue]] = {}
        self.auditions: list[AuditionEvidence] = []
        self.tasks: dict[TaskId, ProcurementTask] = {}
        self.grants: dict[GrantId, SpendGrant] = {}
        self.reservations: list[GrantReservation] = []
        self.agents: dict[AgentId, AgentDefinition] = {}
        self.prompt_versions: dict[PromptVersionId, PromptVersion] = {}
        self.eval_reports: dict[PromptVersionId, EvalReport] = {}
        self.heads: dict[MissionId, LedgerHead] = {}
        # Row locks taken, grouped per transaction: the global order is a
        # WITHIN-transaction contract (design/02 §7; wave-2 finding 23).
        self.lock_sessions: list[list[LockRank]] = []
        self.chained_events: dict[MissionId, list[ChainedEvent]] = {}
        self.rail_operations: list[RailOperation] = []
        self.cases: dict[AttemptId, ReconciliationCase] = {}
        self.provider_response_artifacts: dict[UUID, ProviderResponseArtifact] = {}
        self.outcome_verifications: dict[UUID, OutcomeVerificationRecord] = {}
        self.call_log: list[str] = []

    @property
    def locks(self) -> list[LockRank]:
        """Locks taken in the most recent transaction."""
        return self.lock_sessions[-1] if self.lock_sessions else []

    def record_lock(self, rank: LockRank) -> None:
        """Append to the current transaction's acquisition sequence."""
        if not self.lock_sessions:
            self.lock_sessions.append([])
        self.lock_sessions[-1].append(rank)

    def ledger_types(self, mission_id: MissionId) -> list[str]:
        return [event.envelope.event_type for event in self.chained_events.get(mission_id, [])]

    def rail_calls(self) -> list[str]:
        rail_prefixes = ("x402.", "cards.", "merchant.")
        return [entry for entry in self.call_log if entry.startswith(rail_prefixes)]


class _Mandates:
    def __init__(self, stores: Stores) -> None:
        self._stores = stores

    async def add(self, mandate: Mandate) -> None:
        self._stores.mandates[mandate.id] = mandate

    async def get(self, mission_id: MissionId) -> Mandate | None:
        return self._stores.mandates.get(mission_id)

    async def get_for_update(self, mission_id: MissionId) -> Mandate:
        self._stores.record_lock(LockRank.MISSION)
        return self._stores.mandates[mission_id]


class _Pools:
    def __init__(self, stores: Stores) -> None:
        self._stores = stores

    async def add(self, pool: BudgetPool) -> None:
        self._stores.pools[pool.id] = pool

    async def add_funding_account(self, account: Account) -> None:
        self._stores.funding_accounts[account.mission_id] = account

    async def funding_account(self, mission_id: MissionId) -> Account:
        return self._stores.funding_accounts[mission_id]

    async def get_for_update(self, pool_id: PoolId) -> BudgetPool:
        self._stores.record_lock(LockRank.ACCOUNTS)
        return self._stores.pools[pool_id]

    async def with_accounts_locked(self, mission_id: MissionId) -> tuple[BudgetPool, ...]:
        pools = [pool for pool in self._stores.pools.values() if pool.mission_id == mission_id]
        return tuple(sorted(pools, key=lambda pool: str(pool.accounts.available.id)))

    async def record_journal(self, entry: JournalEntry) -> None:
        self._stores.journals.append(entry)


class _Proposals:
    def __init__(self, stores: Stores) -> None:
        self._stores = stores

    async def add(self, proposal: PaymentProposal) -> None:
        self._stores.proposals[proposal.id] = proposal

    async def get(self, proposal_id: PaymentId) -> PaymentProposal | None:
        return self._stores.proposals.get(proposal_id)

    async def get_for_update(self, proposal_id: PaymentId) -> PaymentProposal:
        self._stores.record_lock(LockRank.PROPOSAL)
        return self._stores.proposals[proposal_id]

    async def append_policy_evaluation(self, evaluation: PolicyEvaluation) -> None:
        self._stores.evaluations.append(evaluation)

    async def evaluations_for(self, proposal_id: PaymentId) -> tuple[PolicyEvaluation, ...]:
        return tuple(
            evaluation
            for evaluation in self._stores.evaluations
            if evaluation.proposal_id == proposal_id
        )


class _Attempts:
    def __init__(self, stores: Stores) -> None:
        self._stores = stores

    async def add(self, attempt: PaymentAttempt) -> None:
        self._stores.attempts[attempt.id] = attempt

    async def get(self, attempt_id: AttemptId) -> PaymentAttempt:
        return self._stores.attempts[attempt_id]

    async def get_for_update(self, attempt_id: AttemptId) -> PaymentAttempt:
        self._stores.record_lock(LockRank.ATTEMPT)
        return self._stores.attempts[attempt_id]

    async def by_idempotency_key(self, key: str) -> PaymentAttempt | None:
        for attempt in self._stores.attempts.values():
            if attempt.idempotency_key == key:
                return attempt
        return None


class _Credentials:
    def __init__(self, stores: Stores) -> None:
        self._stores = stores

    async def add(self, credential: Credential) -> None:
        self._stores.credentials[credential.proposal_id] = credential

    async def for_proposal(self, proposal_id: PaymentId) -> Credential | None:
        return self._stores.credentials.get(proposal_id)


class _Offers:
    def __init__(self, stores: Stores) -> None:
        self._stores = stores

    async def add(self, offer: ProviderOffer) -> None:
        self._stores.offers[offer.id] = offer

    async def get(self, offer_id: OfferId) -> ProviderOffer:
        return self._stores.offers[offer_id]

    async def for_mission(self, mission_id: MissionId) -> tuple[ProviderOffer, ...]:
        return tuple(
            offer for offer in self._stores.offers.values() if offer.mission_id == mission_id
        )

    async def mark_selected(
        self,
        mission_id: MissionId,
        offer_id: OfferId,
        *,
        scoring_policy_version: str = "repository-selection",
        scoring_policy_hash: str = "repository-selection",
        term_breakdown: Mapping[str, JsonValue] | None = None,
    ) -> None:
        self._stores.selected_offer[mission_id] = offer_id
        self._stores.selection_breakdowns[mission_id] = {
            "scoring_policy_version": scoring_policy_version,
            "scoring_policy_hash": scoring_policy_hash,
            "term_breakdown": dict(term_breakdown or {}),
        }

    async def selected_for_mission(self, mission_id: MissionId) -> ProviderOffer | None:
        offer_id = self._stores.selected_offer.get(mission_id)
        return self._stores.offers[offer_id] if offer_id is not None else None


class _Auditions:
    def __init__(self, stores: Stores) -> None:
        self._stores = stores

    async def add(self, evidence: AuditionEvidence) -> None:
        self._stores.auditions.append(evidence)

    async def for_mission(self, mission_id: MissionId) -> tuple[AuditionEvidence, ...]:
        return tuple(item for item in self._stores.auditions if item.mission_id == mission_id)


class _Tasks:
    def __init__(self, stores: Stores) -> None:
        self._stores = stores

    async def add(self, task: ProcurementTask) -> None:
        self._stores.tasks[task.id] = task

    async def get(self, task_id: TaskId) -> ProcurementTask:
        return self._stores.tasks[task_id]

    async def purchase_task(self, mission_id: MissionId) -> ProcurementTask | None:
        for task in self._stores.tasks.values():
            if task.mission_id == mission_id and task.kind is TaskKind.PURCHASE:
                return task
        return None

    async def audition_task_for(
        self, mission_id: MissionId, provider_id: ProviderId
    ) -> ProcurementTask | None:
        for task in self._stores.tasks.values():
            if (
                task.mission_id == mission_id
                and task.kind is TaskKind.AUDITION
                and task.provider_id == provider_id
            ):
                return task
        return None

    async def update_status(self, task_id: TaskId, status: TaskStatus) -> None:
        self._stores.tasks[task_id] = dataclasses.replace(
            self._stores.tasks[task_id], status=status
        )


class _Grants:
    def __init__(self, stores: Stores) -> None:
        self._stores = stores

    async def add(self, grant: SpendGrant) -> None:
        self._stores.grants[grant.id] = grant

    async def mission_grant_for_update(
        self, agent_id: AgentId, mission_id: MissionId
    ) -> SpendGrant | None:
        self._stores.record_lock(LockRank.GRANT)
        for grant in self._stores.grants.values():
            if grant.agent_id == agent_id and grant.mission_id == mission_id:
                return grant
        return None

    async def org_grant_for_update(self, agent_id: AgentId) -> SpendGrant | None:
        self._stores.record_lock(LockRank.GRANT)
        for grant in self._stores.grants.values():
            if grant.agent_id == agent_id and grant.mission_id is None:
                return grant
        return None

    async def add_reservation(self, reservation: GrantReservation) -> None:
        self._stores.reservations.append(reservation)

    async def reservation_for_proposal(self, proposal_id: PaymentId) -> GrantReservation | None:
        self._stores.record_lock(LockRank.GRANT)
        for reservation in self._stores.reservations:
            if reservation.proposal_id == proposal_id:
                return reservation
        return None

    async def reserved_total(self, grant_id: GrantId) -> Money:
        total = sum(
            reservation.amount.amount_minor
            for reservation in self._stores.reservations
            if reservation.grant_id == grant_id and reservation.status.value != "released"
        )
        return Money(total, USD)


class _Agents:
    def __init__(self, stores: Stores) -> None:
        self._stores = stores

    async def add(self, agent: AgentDefinition) -> None:
        self._stores.agents[agent.id] = agent

    async def get(self, agent_id: AgentId) -> AgentDefinition:
        return self._stores.agents[agent_id]

    async def get_for_update(self, agent_id: AgentId) -> AgentDefinition:
        self._stores.record_lock(LockRank.GRANT)
        return self._stores.agents[agent_id]

    async def by_name(self, name: str) -> AgentDefinition | None:
        for agent in self._stores.agents.values():
            if agent.name == name:
                return agent
        return None


class _PromptVersions:
    def __init__(self, stores: Stores) -> None:
        self._stores = stores

    async def add(self, prompt: PromptVersion) -> None:
        self._stores.prompt_versions[prompt.id] = prompt

    async def get(self, prompt_version_id: PromptVersionId) -> PromptVersion:
        return self._stores.prompt_versions[prompt_version_id]

    async def latest_version(self, agent_id: AgentId) -> int:
        versions = [
            prompt.version
            for prompt in self._stores.prompt_versions.values()
            if prompt.agent_id == agent_id
        ]
        return max(versions, default=0)

    async def replace(self, prompt: PromptVersion) -> None:
        self._stores.prompt_versions[prompt.id] = prompt

    async def eval_report(self, prompt_version_id: PromptVersionId) -> EvalReport | None:
        return self._stores.eval_reports.get(prompt_version_id)

    async def save_eval_report(
        self, prompt_version_id: PromptVersionId, report: EvalReport
    ) -> None:
        if prompt_version_id in self._stores.eval_reports:
            raise RuntimeError("eval_report is write-once (NULL→value, like the DB trigger)")
        self._stores.eval_reports[prompt_version_id] = report


class _LedgerHeads:
    def __init__(self, stores: Stores) -> None:
        self._stores = stores

    async def head(self, mission_id: MissionId) -> LedgerHead:
        return self._stores.heads.get(mission_id, LedgerHead(mission_id=mission_id))

    async def append(self, mission_id: MissionId, draft: EventDraft) -> ChainedEvent:
        if draft.causation_id is not None:
            existing = next(
                (
                    event
                    for event in self._stores.chained_events.get(mission_id, ())
                    if event.envelope.causation_id == draft.causation_id
                ),
                None,
            )
            if existing is not None:
                return existing
        head = await self.head(mission_id)
        event, new_head = append(head, draft)
        self._stores.heads[mission_id] = new_head
        self._stores.chained_events.setdefault(mission_id, []).append(event)
        return event


class _RailOperations:
    def __init__(self, stores: Stores) -> None:
        self._stores = stores

    async def add(self, operation: RailOperation) -> None:
        self._stores.rail_operations.append(operation)

    async def by_key(
        self, rail: Rail, operation_type: RailOperationType, idempotency_key: str
    ) -> RailOperation | None:
        for operation in self._stores.rail_operations:
            if (
                operation.rail is rail
                and operation.operation_type is operation_type
                and operation.idempotency_key == idempotency_key
            ):
                return operation
        return None

    async def by_id(self, operation_id: UUID) -> RailOperation | None:
        return next(
            (
                operation
                for operation in self._stores.rail_operations
                if operation.id == operation_id
            ),
            None,
        )

    async def try_take_over(
        self, operation_id: UUID, owner: UUID, lease_expires_at: datetime
    ) -> bool:
        operation = self._by_id(operation_id)
        if operation.status not in {
            RailOperationStatus.IN_PROGRESS,
            RailOperationStatus.PREPARED,
            RailOperationStatus.UNKNOWN,
        }:
            return False
        if (
            operation.owner is not None
            and operation.owner != owner
            and operation.lease_expires_at is not None
            and operation.lease_expires_at > FIXED_INSTANT
        ):
            return False
        operation.owner = owner
        operation.lease_expires_at = lease_expires_at
        return True

    async def claim_unfinished(
        self, owner: UUID, lease_expires_at: datetime, limit: int
    ) -> tuple[RailOperation, ...]:
        claimed: list[RailOperation] = []
        for operation in self._stores.rail_operations:
            if len(claimed) == limit:
                break
            if operation.operation_type not in {
                RailOperationType.SUBMIT_PAYMENT,
                RailOperationType.FREEZE_CARD,
                RailOperationType.RETIRE_CARD,
                RailOperationType.REVERSE_PAYMENT,
                RailOperationType.REFUND_PAYMENT,
                RailOperationType.PROBE_AUTHORIZATION,
            }:
                continue
            if await self.try_take_over(operation.id, owner, lease_expires_at):
                claimed.append(operation)
        return tuple(claimed)

    async def complete(
        self,
        operation_id: UUID,
        external_ref: str | None,
        response_redacted: Mapping[str, object] | None = None,
    ) -> None:
        operation = self._by_id(operation_id)
        operation.status = RailOperationStatus.SUCCEEDED
        operation.external_ref = external_ref
        operation.response_redacted = (
            dict(response_redacted) if response_redacted is not None else None
        )
        operation.lease_expires_at = None

    async def mark_unknown(self, operation_id: UUID, failure_class: str) -> None:
        operation = self._by_id(operation_id)
        operation.status = RailOperationStatus.UNKNOWN
        operation.failure_class = failure_class
        operation.lease_expires_at = None

    async def fail(self, operation_id: UUID, failure_class: str) -> None:
        operation = self._by_id(operation_id)
        operation.status = RailOperationStatus.FAILED
        operation.failure_class = failure_class
        operation.lease_expires_at = None

    def _by_id(self, operation_id: UUID) -> RailOperation:
        return next(
            operation for operation in self._stores.rail_operations if operation.id == operation_id
        )


class _Cases:
    def __init__(self, stores: Stores) -> None:
        self._stores = stores

    async def open(self, case: ReconciliationCase) -> None:
        self._stores.cases[case.attempt_id] = case

    async def for_attempt(self, attempt_id: AttemptId) -> ReconciliationCase | None:
        return self._stores.cases.get(attempt_id)


class _ProviderResponseArtifacts:
    def __init__(self, stores: Stores) -> None:
        self._stores = stores

    async def add(self, artifact: ProviderResponseArtifact) -> None:
        self._stores.provider_response_artifacts[artifact.id] = artifact

    async def get(self, artifact_id: UUID) -> ProviderResponseArtifact | None:
        return self._stores.provider_response_artifacts.get(artifact_id)

    async def for_attempt(self, attempt_id: AttemptId) -> ProviderResponseArtifact | None:
        return next(
            (
                artifact
                for artifact in self._stores.provider_response_artifacts.values()
                if artifact.attempt_id == attempt_id
            ),
            None,
        )


class _OutcomeVerifications:
    def __init__(self, stores: Stores) -> None:
        self._stores = stores

    async def add(self, verification: OutcomeVerificationRecord) -> None:
        self._stores.outcome_verifications[verification.id] = verification

    async def get(self, verification_id: UUID) -> OutcomeVerificationRecord | None:
        return self._stores.outcome_verifications.get(verification_id)

    async def for_attempt(self, attempt_id: AttemptId) -> OutcomeVerificationRecord | None:
        return next(
            (
                verification
                for verification in self._stores.outcome_verifications.values()
                if verification.attempt_id == attempt_id
            ),
            None,
        )


class FakeUnitOfWork:
    """In-memory UnitOfWork over shared Stores; commits are logged for ordering tests."""

    def __init__(self, stores: Stores) -> None:
        self.stores = stores
        self.mandates = _Mandates(stores)
        self.pools = _Pools(stores)
        self.proposals = _Proposals(stores)
        self.attempts = _Attempts(stores)
        self.credentials = _Credentials(stores)
        self.offers = _Offers(stores)
        self.auditions = _Auditions(stores)
        self.tasks = _Tasks(stores)
        self.grants = _Grants(stores)
        self.agents = _Agents(stores)
        self.prompt_versions = _PromptVersions(stores)
        self.ledger_head = _LedgerHeads(stores)
        self.rail_operations = _RailOperations(stores)
        self.reconciliation_cases = _Cases(stores)
        self.provider_response_artifacts = _ProviderResponseArtifacts(stores)
        self.outcome_verifications = _OutcomeVerifications(stores)
        self.committed = False

    async def __aenter__(self) -> Self:
        self.stores.lock_sessions.append([])
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        return None

    async def commit(self) -> None:
        self.committed = True
        self.stores.call_log.append("uow.commit")

    async def rollback(self) -> None:
        self.stores.call_log.append("uow.rollback")


def uow_factory(stores: Stores):
    def factory() -> FakeUnitOfWork:
        return FakeUnitOfWork(stores)

    return factory


class FixedClock:
    def __init__(self, instant: datetime = FIXED_INSTANT) -> None:
        self._instant = instant

    def now(self) -> datetime:
        return self._instant


class SequentialIds:
    def __init__(self, start: int = 0x1000) -> None:
        self._next = start

    def new_id(self) -> UUID:
        self._next += 1
        return UUID(int=self._next)


class RecordingPublisher:
    def __init__(self) -> None:
        self.published: list[DomainEvent] = []

    async def publish(self, events: Sequence[DomainEvent]) -> None:
        self.published.extend(events)


class FakeX402Payment:
    def __init__(self, stores: Stores, outcome: Receipt | PaymentFailure | None = None) -> None:
        self._stores = stores
        self.outcome = (
            outcome
            if outcome is not None
            else Receipt(amount=Money(0, USD), tx_hash="0xdefault", payload={})
        )
        self.requests: list[tuple[PaymentRequest, str]] = []

    async def pay(self, request: PaymentRequest, idempotency_key: str) -> Receipt | PaymentFailure:
        self._stores.call_log.append("x402.pay")
        self.requests.append((request, idempotency_key))
        return self.outcome


class FakeAuditionRunner:
    def __init__(
        self, stores: Stores, outcome: AuditionLabels | InvocationFailure | None = None
    ) -> None:
        self._stores = stores
        self.outcome = (
            outcome
            if outcome is not None
            else AuditionLabels(labels={"ticket-1": "billing"}, latency_ms=1200)
        )
        self.runs: list[AuditionRun] = []

    async def run(self, request: AuditionRun) -> AuditionLabels | InvocationFailure:
        self._stores.call_log.append("runner.run")
        self.runs.append(request)
        return self.outcome


class FakeProviderEvidenceQueries:
    """Mutable candidate-row catalog shared by planner and scorer tests."""

    def __init__(self, results: Sequence[ProviderEvidenceCandidateSet] = ()) -> None:
        self.results = list(results)
        self.queries: list[ReusableEvidenceQuery] = []

    async def candidates(
        self, query: ReusableEvidenceQuery
    ) -> tuple[ProviderEvidenceCandidateSet, ...]:
        self.queries.append(query)
        return tuple(self.results)


class FakeHiddenSets:
    """Buyer-owned tickets and keys for application-layer grading tests."""

    def __init__(self, answers: Mapping[str, Mapping[str, str]]) -> None:
        self._answers = answers

    def tickets(self, dataset_ref: str) -> tuple[HiddenTicket, ...]:
        return tuple(
            HiddenTicket(id=ticket_id, text=f"ticket text {ticket_id}")
            for ticket_id in self._answers[dataset_ref]
        )

    def answer_key(self, dataset_ref: str) -> Mapping[str, str]:
        return self._answers[dataset_ref]


class FakeCardIssuance:
    def __init__(self, stores: Stores) -> None:
        self._stores = stores
        self.requests: list[IssueCardRequest] = []

        self.issued_by_key: dict[str, IssuedCard] = {}
        self.findable: bool = True

    async def issue_card(self, request: IssueCardRequest) -> IssuedCard:
        self._stores.call_log.append("cards.issue_card")
        self.requests.append(request)
        card = IssuedCard(card_ref=f"card:{request.idempotency_key}")
        self.issued_by_key[request.idempotency_key] = card
        return card

    async def find_issued_card(self, idempotency_key: str) -> IssuedCard | None:
        """Mirror the issuer's replay-by-key lookup used on ambiguous resume."""
        self._stores.call_log.append("cards.find_issued_card")
        if not self.findable:
            return None
        return self.issued_by_key.get(idempotency_key)


class FakeCardLifecycle:
    def __init__(self, stores: Stores) -> None:
        self._stores = stores
        self.frozen: list[tuple[str, str]] = []
        self.retired: list[tuple[str, str]] = []
        self.states: dict[str, CredentialState] = {}
        self.on_state: Callable[[], None] | None = None
        self.on_freeze: Callable[[], None] | None = None
        self.on_retire: Callable[[], None] | None = None

    async def freeze_card(self, card_ref: str, idempotency_key: str) -> None:
        self._stores.call_log.append("cards.freeze_card")
        self.frozen.append((card_ref, idempotency_key))
        self.states[card_ref] = CredentialState.LOCKED
        if self.on_freeze is not None:
            self.on_freeze()

    async def retire_card(self, card_ref: str, idempotency_key: str) -> None:
        self._stores.call_log.append("cards.retire_card")
        self.retired.append((card_ref, idempotency_key))
        self.states[card_ref] = CredentialState.RETIRED
        if self.on_retire is not None:
            self.on_retire()

    async def card_state(self, card_ref: str) -> CredentialState:
        self._stores.call_log.append("cards.card_state")
        if self.on_state is not None:
            self.on_state()
        return self.states.get(card_ref, CredentialState.ACTIVE)


class FakeCardTransactions:
    def __init__(self, stores: Stores, transactions: tuple[CardTransaction, ...] = ()) -> None:
        self._stores = stores
        self.transactions = transactions
        self.queries: list[tuple[str, CardAuthStatus]] = []

    async def list_transactions(
        self, card_ref: str, status: CardAuthStatus
    ) -> tuple[CardTransaction, ...]:
        self._stores.call_log.append("cards.list_transactions")
        self.queries.append((card_ref, status))
        return tuple(
            transaction for transaction in self.transactions if transaction.status is status
        )


class FakeCardRollback:
    def __init__(
        self,
        stores: Stores,
        state: CardRollbackState = CardRollbackState.NOT_FOUND,
        transaction_id: str | None = None,
    ) -> None:
        self._stores = stores
        self.state = state
        self.transaction_id = transaction_id
        self.queries: list[CardRollbackQuery] = []
        self.reversals: list[CardRollbackRequest] = []
        self.refunds: list[CardRollbackRequest] = []
        self.on_reverse: Callable[[], None] | None = None
        self.on_refund: Callable[[], None] | None = None

    async def inspect(self, query: CardRollbackQuery) -> CardRollbackResult:
        self._stores.call_log.append("cards.inspect_rollback")
        self.queries.append(query)
        return CardRollbackResult(self.state, self.transaction_id)

    async def reverse(self, request: CardRollbackRequest) -> CardRollbackResult:
        self._stores.call_log.append("cards.reverse")
        self.reversals.append(request)
        if self.on_reverse is not None:
            self.on_reverse()
        self.state = CardRollbackState.REVERSED
        return CardRollbackResult(self.state, self.transaction_id, {"verified": True})

    async def refund(self, request: CardRollbackRequest) -> CardRollbackResult:
        self._stores.call_log.append("cards.refund")
        self.refunds.append(request)
        if self.on_refund is not None:
            self.on_refund()
        self.state = CardRollbackState.REFUNDED
        return CardRollbackResult(self.state, self.transaction_id, {"verified": True})


class FakeMerchantSimulator:
    def __init__(self, stores: Stores, result: AuthorizationResult | None = None) -> None:
        self._stores = stores
        self.result = (
            result
            if result is not None
            else AuthorizationResult(approved=True, auth_id="auth-1", declined_reason=None)
        )
        self.calls: list[tuple[str, str, Money]] = []

    async def simulate_authorization(
        self, card_ref: str, merchant_id: str, amount: Money
    ) -> AuthorizationResult:
        self._stores.call_log.append("merchant.simulate_authorization")
        self.calls.append((card_ref, merchant_id, amount))
        return self.result

    async def authorize(self, request: CardAuthorizationRequest) -> AuthorizationResult:
        return await self.simulate_authorization(
            request.card_ref, request.merchant_id, request.amount
        )


class FakeX402Status:
    def __init__(self, stores: Stores, report: SettlementReport | None = None) -> None:
        self._stores = stores
        self.report = (
            report
            if report is not None
            else SettlementReport(status=SettlementStatus.UNKNOWN, tx_hash=None, amount_minor=None)
        )
        self.queries: list[str] = []

    async def query_settlement(self, idempotency_key: str) -> SettlementReport:
        self._stores.call_log.append("x402.query_settlement")
        self.queries.append(idempotency_key)
        return self.report


class FakeMandateCompiler:
    def __init__(self, payload: Mapping[str, object]) -> None:
        self.payload = payload
        self.requests: list[str] = []

    async def compile(self, nl_request: str) -> Mapping[str, object]:
        self.requests.append(nl_request)
        return self.payload


class FakeNormalizer:
    def __init__(self, candidates: tuple[ProviderNormalization, ...]) -> None:
        self.candidates = candidates
        self.docs_seen: list[tuple[str, ...]] = []

    async def normalize(self, docs: Sequence[str]) -> tuple[ProviderNormalization, ...]:
        self.docs_seen.append(tuple(docs))
        return self.candidates


class FakePromptGenerator:
    def __init__(self, sections: CandidateSections) -> None:
        self.sections = sections
        self.specs: list[PromptSpec] = []

    async def generate(self, spec: PromptSpec) -> CandidateSections:
        self.specs.append(spec)
        return self.sections


class FakeRainWebhookVerifier:
    def __init__(self, event: WebhookEvent) -> None:
        self.event = event
        self.deliveries: list[tuple[dict[str, str], bytes]] = []

    async def verify(self, headers: Mapping[str, str], body: bytes) -> WebhookEvent:
        self.deliveries.append((dict(headers), body))
        return self.event
