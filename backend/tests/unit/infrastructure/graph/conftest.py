"""Graph test harness: real application handlers over stateful fakes.

Path tests run the COMPILED graph end-to-end through the genuine application
and domain layers; only the ports (rails, LLM-ish compilers, clock, locks) are
fakes. The scoped-card rail fake implements the beat-5 decision order and holds
secret sentinels that must never reach checkpoints.
"""

import dataclasses
from collections.abc import Mapping
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from langchain_core.runnables import RunnableConfig

from procuregraph.application.agents.freeze_agent import FreezeAgent
from procuregraph.application.payment.authorize_and_reserve import AuthorizeAndReserve
from procuregraph.application.payment.compensate import Compensate
from procuregraph.application.payment.confirm_settlement import ConfirmSettlement
from procuregraph.application.payment.draft_buyer_proposal import DraftBuyerProposal
from procuregraph.application.payment.execute_payment import ExecutePayment
from procuregraph.application.payment.prepare_rail import PrepareRail
from procuregraph.application.payment.propose_payment import ProposePayment
from procuregraph.application.payment.rail_strategies import (
    RainCardPreparation,
    RainCardRailStrategy,
    X402RailStrategy,
)
from procuregraph.application.payment.reconcile_rail_status import ReconcileRailStatus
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
from procuregraph.application.ports.merchant_auth_simulator import AuthorizationResult
from procuregraph.application.ports.payment_rails import PaymentRailCatalog
from procuregraph.application.ports.provider_doc_normalizer import (
    ProviderCandidate,
    TrustedProviderFacts,
)
from procuregraph.application.ports.x402_payment import (
    PaymentFailure,
    PaymentRequest,
    Receipt,
)
from procuregraph.application.ports.x402_status import SettlementReport, SettlementStatus
from procuregraph.application.procurement.assess_quorum import AssessQuorum
from procuregraph.application.procurement.compile_mandate import CompileMandate
from procuregraph.application.procurement.discover_providers import DiscoverProviders
from procuregraph.application.procurement.evidence_reuse_policy import EvidenceReusePolicy
from procuregraph.application.procurement.plan_evidence import EvidencePlanningMode, PlanEvidence
from procuregraph.application.procurement.run_audition import RunAudition
from procuregraph.application.procurement.select_provider import (
    SelectionScoringConfig,
    SelectProvider,
)
from procuregraph.application.verification.reconcile import Reconcile
from procuregraph.application.verification.record_injection_flags import (
    RecordInjectionFlags,
)
from procuregraph.application.verification.remediate_outcome import RemediateOutcome
from procuregraph.application.verification.verify_outcome import VerifyOutcome
from procuregraph.domain.agents.definition import AgentDefinition
from procuregraph.domain.agents.grant import SpendGrant
from procuregraph.domain.agents.status import AgentStatus
from procuregraph.domain.budget.account import Account, AccountKind
from procuregraph.domain.budget.pool import BudgetPool, PoolKind
from procuregraph.domain.mandate.errors import InvalidMandateError, OverAllocationError
from procuregraph.domain.mandate.mandate import Mandate
from procuregraph.domain.payment.credential import CredentialState
from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.policy.engine import PolicyEngine
from procuregraph.domain.policy.rules import (
    agent_authority_active,
    card_scope_valid,
    mandate_complete,
    merchant_allowlisted,
    no_recurring,
    outside_mandate_scope,
    pool_has_funds,
    task_linked,
    within_envelope,
)
from procuregraph.domain.scoring.evidence_class import EvidenceClass
from procuregraph.domain.scoring.policy_version import ScoringPolicyVersion
from procuregraph.domain.scoring.terms import Provenance, RateCoefficient
from procuregraph.domain.shared.ids import AccountId, AgentId, GrantId, MissionId, ProviderId
from procuregraph.domain.shared.money import USD, Money
from procuregraph.domain.shared.quality import BasisPoints
from procuregraph.infrastructure.graph.build import build_graph
from procuregraph.infrastructure.graph.container import GraphContainer, MissionConfig
from procuregraph.infrastructure.graph.savers import memory_checkpointer
from procuregraph.infrastructure.graph.single_flight import SingleFlight
from procuregraph.infrastructure.graph.state import MissionState, initial_mission_state
from procuregraph.infrastructure.seeds.hidden_sets import FileHiddenSets
from tests.unit.application.conftest import demo_envelope
from tests.unit.application.fakes import (
    FakeMandateCompiler,
    FakeNormalizer,
    FakeProviderEvidenceQueries,
    RecordingPublisher,
    SequentialIds,
    Stores,
    uow_factory,
)

GRAPH_MISSION = "00000000-0000-0000-0000-00000000abc1"
AGENT = AgentId(UUID("00000000-0000-0000-0000-00000000abe1"))

EXACTFLOW_URL = "https://exactflow.example/run"
BUDGETFLOW_URL = "https://budgetflow.example/run"
LEGACY_TRIAL_URL = "https://legacybatch.example/trial"
LEGACY_CHECKOUT_URL = "https://legacybatch.example/checkout"


def _predicted(answer_key: Mapping[str, str], correct: int) -> dict[str, str]:
    return {
        ticket_id: expected if index < correct else ("bug" if expected != "bug" else "billing")
        for index, (ticket_id, expected) in enumerate(answer_key.items())
    }


def _wire_results(answer_key: Mapping[str, str], correct: int) -> dict[str, object]:
    return {
        "results": [
            {"ticket_id": ticket_id, "label": label}
            for ticket_id, label in _predicted(answer_key, correct).items()
        ]
    }


CANDIDATES = (
    ProviderCandidate(
        provider_id="exactflow",
        merchant_id="exactflow",
        merchant_name="ExactFlow",
        category="ai_services",
        rail=Rail.X402,
        price_minor=1800,
        audition_price_minor=5,
        claimed_quality_bp=9800,
        endpoint_url=EXACTFLOW_URL,
    ),
    ProviderCandidate(
        provider_id="budgetflow",
        merchant_id="budgetflow",
        merchant_name="BudgetFlow",
        category="ai_services",
        rail=Rail.X402,
        price_minor=400,
        audition_price_minor=2,
        claimed_quality_bp=9500,
        endpoint_url=BUDGETFLOW_URL,
    ),
    ProviderCandidate(
        provider_id="legacybatch",
        merchant_id="legacybatch",
        merchant_name="LegacyBatch",
        category="ai_services",
        rail=Rail.RAIN_CARD,
        price_minor=1200,
        audition_price_minor=0,
        claimed_quality_bp=9600,
        endpoint_url=LEGACY_CHECKOUT_URL,
        trial_endpoint_url=LEGACY_TRIAL_URL,
    ),
)

TRUSTED_PROVIDERS = {
    candidate.provider_id: TrustedProviderFacts(
        merchant_id=candidate.merchant_id,
        merchant_name=candidate.merchant_name,
        category=candidate.category,
        rail=candidate.rail,
        endpoint_url=candidate.endpoint_url,
        trial_endpoint_url=candidate.trial_endpoint_url,
        price_minor=candidate.price_minor,
        audition_price_minor=candidate.audition_price_minor,
    )
    for candidate in CANDIDATES
}

SCORING = SelectionScoringConfig(
    policy=ScoringPolicyVersion(version="scoring-v1", content_hash="sha256:scoring"),
    drift_by_class={
        EvidenceClass.MEASURED_TRIAL: RateCoefficient(
            BasisPoints(250), Provenance.COLD_START_DEFAULT
        )
    },
    retry_by_provider={
        ProviderId("exactflow"): RateCoefficient(
            BasisPoints(200), Provenance.HISTORICAL_VERIFIED_OUTCOMES
        )
    },
)


class AdvancingClock:
    """Fake clock: every port latency is simulated by explicit advance() calls."""

    def __init__(self) -> None:
        self._now = datetime(2026, 8, 4, 12, 0, 0, tzinfo=UTC)
        self._start = self._now

    def now(self) -> datetime:
        return self._now

    def advance(self, seconds: float) -> None:
        self._now = self._now + timedelta(seconds=seconds)

    @property
    def elapsed_seconds(self) -> float:
        return (self._now - self._start).total_seconds()


class MemoryLocks:
    """In-memory MissionLockPort: refuse when the key is already held."""

    def __init__(self) -> None:
        self.held: set[int] = set()

    @asynccontextmanager
    async def hold(self, key: int):
        if key in self.held:
            yield False
            return
        self.held.add(key)
        try:
            yield True
        finally:
            self.held.discard(key)


class ScopedCardRailFake:
    """Beat-5 scoped-card rail: issuance + lifecycle + merchant auth decision order.

    Holds secret sentinels (PAN/CVC) that must never appear in checkpoints.
    """

    PAN_SENTINEL = "4111111111111111"
    CVC_SENTINEL = "CVC-999-SENTINEL"

    def __init__(self, stores: Stores, clock: AdvancingClock) -> None:
        self._stores = stores
        self._clock = clock
        self.cards: dict[str, dict[str, object]] = {}
        self.transactions: dict[str, list[CardTransaction]] = {}
        self.transaction_amount_override: int | None = None

    async def issue_card(self, request: IssueCardRequest) -> IssuedCard:
        self._stores.call_log.append("cards.issue_card")
        self._clock.advance(1)
        card_ref = f"card:{request.idempotency_key}"
        self.cards.setdefault(
            card_ref,
            {
                "merchant_lock": request.scope.merchant_lock,
                "limit_minor": request.scope.limit.amount_minor,
                "state": "active",
                "used": False,
                "pan": self.PAN_SENTINEL,
                "cvc": self.CVC_SENTINEL,
            },
        )
        return IssuedCard(card_ref=card_ref)

    async def freeze_card(self, card_ref: str, idempotency_key: str) -> None:
        del idempotency_key
        self._stores.call_log.append("cards.freeze_card")
        self.cards[card_ref]["state"] = "locked"

    async def retire_card(self, card_ref: str, idempotency_key: str) -> None:
        del idempotency_key
        self._stores.call_log.append("cards.retire_card")
        card = self._card_by_ref_or_credential(card_ref)
        if card is not None:
            card["state"] = "retired"

    async def card_state(self, card_ref: str) -> CredentialState:
        card = self._card_by_ref_or_credential(card_ref)
        if card is None:
            return CredentialState.EXPIRED
        return {
            "active": CredentialState.ACTIVE,
            "locked": CredentialState.LOCKED,
            "retired": CredentialState.RETIRED,
        }[str(card["state"])]

    async def simulate_authorization(
        self, card_ref: str, merchant_id: str, amount: Money
    ) -> AuthorizationResult:
        self._stores.call_log.append("merchant.simulate_authorization")
        self._clock.advance(1)
        card = self._card_by_ref_or_credential(card_ref)
        if card is None or card["state"] != "active" or card["used"]:
            return AuthorizationResult(
                approved=False, auth_id=None, declined_reason="card_inactive"
            )
        if merchant_id != card["merchant_lock"]:
            return AuthorizationResult(
                approved=False, auth_id=None, declined_reason="merchant_not_allowed"
            )
        if amount.amount_minor > int(str(card["limit_minor"])):
            return AuthorizationResult(approved=False, auth_id=None, declined_reason="over_limit")
        card["used"] = True
        auth_id = f"auth:{len(self.transactions) + 1}"
        ref = self._ref_of(card)
        self.transactions.setdefault(ref, []).append(
            CardTransaction(
                auth_id=auth_id,
                merchant_id=merchant_id,
                amount_minor=self.transaction_amount_override or amount.amount_minor,
                status=CardAuthStatus.SETTLED,
            )
        )
        return AuthorizationResult(approved=True, auth_id=auth_id, declined_reason=None)

    async def authorize(self, request: CardAuthorizationRequest) -> AuthorizationResult:
        return await self.simulate_authorization(
            request.card_ref, request.merchant_id, request.amount
        )

    async def list_transactions(
        self, card_ref: str, status: CardAuthStatus
    ) -> tuple[CardTransaction, ...]:
        del status
        self._stores.call_log.append("cards.list_transactions")
        card = self._card_by_ref_or_credential(card_ref)
        if card is None:
            return ()
        return tuple(self.transactions.get(self._ref_of(card), ()))

    async def inspect(self, query: CardRollbackQuery) -> CardRollbackResult:
        records = tuple(
            record
            for record in await self.list_transactions(query.card_ref, CardAuthStatus.SETTLED)
            if record.merchant_id == query.merchant_id
            and record.amount_minor == query.amount.amount_minor
            and (query.transaction_id is None or record.auth_id == query.transaction_id)
        )
        if not records:
            return CardRollbackResult(CardRollbackState.NOT_FOUND, None)
        if len(records) != 1:
            return CardRollbackResult(CardRollbackState.UNKNOWN, None)
        return CardRollbackResult(CardRollbackState.SETTLED, records[0].auth_id)

    async def reverse(self, request: CardRollbackRequest) -> CardRollbackResult:
        return CardRollbackResult(CardRollbackState.REVERSED, request.query.transaction_id)

    async def refund(self, request: CardRollbackRequest) -> CardRollbackResult:
        ref = self._ref_of(self._card_by_ref_or_credential(request.query.card_ref) or {})
        self.transactions[ref] = [
            transaction
            for transaction in self.transactions.get(ref, [])
            if transaction.auth_id != request.query.transaction_id
        ]
        return CardRollbackResult(CardRollbackState.REFUNDED, request.query.transaction_id)

    def _card_by_ref_or_credential(self, ref: str) -> dict[str, object] | None:
        if ref in self.cards:
            return self.cards[ref]
        # Use cases pass the credential id; every issued card maps to the one
        # credential of its proposal, so a single-card mission resolves uniquely.
        if len(self.cards) == 1:
            return next(iter(self.cards.values()))
        return None

    def _ref_of(self, card: dict[str, object]) -> str:
        return next(ref for ref, held in self.cards.items() if held is card)


class _RetirementProof:
    def __init__(self, stores: Stores, cards: ScopedCardRailFake) -> None:
        self._stores = stores
        self._cards = cards

    async def prove_retirement(self, mission_id: MissionId) -> bool:
        del mission_id
        self._stores.call_log.append("card_probes.prove_retirement")
        if self._cards.cards:
            card_ref, card = next(iter(self._cards.cards.items()))
            result = await self._cards.simulate_authorization(
                card_ref,
                str(card["merchant_lock"]),
                Money(int(str(card["limit_minor"])), USD),
            )
            if result.approved:
                raise RuntimeError("retired graph-step proof unexpectedly authorized")
        return True


class GraphX402Fake:
    """Per-endpoint x402 outcomes; holds signing-secret sentinels."""

    PRIVATE_KEY_SENTINEL = "0xPRIVATEKEYSENTINELdeadbeef"
    SIGNED_PAYLOAD_SENTINEL = "SIGNED-PAYLOAD-SENTINEL"

    def __init__(self, stores: Stores, clock: AdvancingClock) -> None:
        self._stores = stores
        self._clock = clock
        self.outcomes: dict[str, Receipt | PaymentFailure] = {}
        self.purchase_outcomes: dict[str, Receipt | PaymentFailure] = {}
        self.calls: list[tuple[str, str]] = []

    async def pay(self, request: PaymentRequest, idempotency_key: str) -> Receipt | PaymentFailure:
        self._stores.call_log.append("x402.pay")
        self._clock.advance(3)
        self.calls.append((request.endpoint_url, idempotency_key))
        if idempotency_key.startswith("attempt:"):
            outcome = self.purchase_outcomes.get(request.endpoint_url)
        else:
            outcome = self.outcomes.get(request.endpoint_url)
        if outcome is None:
            return Receipt(amount=request.max_amount, tx_hash="0xdefault", payload={})
        return outcome


class GraphAuditionRunnerFake:
    """Per-dataset provider labels for trial auditions and verification."""

    def __init__(self, stores: Stores, clock: AdvancingClock) -> None:
        self._stores = stores
        self._clock = clock
        self.outcomes: dict[str, AuditionLabels | InvocationFailure] = {}

    async def run(self, request: AuditionRun) -> AuditionLabels | InvocationFailure:
        self._stores.call_log.append("runner.run")
        self._clock.advance(5)
        outcome = self.outcomes.get(request.dataset_ref)
        if outcome is None:
            return AuditionLabels(labels={}, latency_ms=1200)
        return outcome


class GraphX402StatusFake:
    def __init__(self, stores: Stores) -> None:
        self._stores = stores
        self.report = SettlementReport(
            status=SettlementStatus.UNKNOWN, tx_hash=None, amount_minor=None
        )

    async def query_settlement(self, idempotency_key: str) -> SettlementReport:
        del idempotency_key
        self._stores.call_log.append("x402.query_settlement")
        return self.report


@dataclasses.dataclass
class GraphHarness:
    stores: Stores
    clock: AdvancingClock
    publisher: RecordingPublisher
    card_rail: ScopedCardRailFake
    x402: GraphX402Fake
    runner_port: GraphAuditionRunnerFake
    provider_evidence: FakeProviderEvidenceQueries
    x402_status: GraphX402StatusFake
    container: GraphContainer
    locks: MemoryLocks

    def graph(self):
        return build_graph(self.container, checkpointer=memory_checkpointer())

    def single_flight(self) -> SingleFlight:
        return SingleFlight(self.locks)


def seed_agent(stores: Stores, mission_id: str = GRAPH_MISSION) -> None:
    stores.agents[AGENT] = AgentDefinition(
        id=AGENT,
        name="ticket-buyer",
        description="buys ticket processing",
        status=AgentStatus.ACTIVE,
    )
    mission_grant = GrantId(uuid4())
    org_grant = GrantId(uuid4())
    stores.grants[mission_grant] = SpendGrant(
        id=mission_grant,
        agent_id=AGENT,
        mission_id=MissionId(UUID(mission_id)),
        max_per_task=Money(2000, USD),
        granted_by="operator@example.com",
        max_total=Money(2000, USD),
    )
    stores.grants[org_grant] = SpendGrant(
        id=org_grant,
        agent_id=AGENT,
        mission_id=None,
        max_per_task=Money(5000, USD),
        granted_by="operator@example.com",
        max_total=None,
    )


def seed_compiled_mission(
    stores: Stores,
    ids: SequentialIds,
    envelope: Mapping[str, object],
    mission_id: str = GRAPH_MISSION,
) -> None:
    """Model the real API boundary: graph runs start after mandate persistence."""
    fields = envelope.get("mandate")
    if not isinstance(fields, Mapping):
        return
    typed_mission_id = MissionId(UUID(mission_id))
    try:
        mandate = Mandate.compile_from(typed_mission_id, fields)
    except (InvalidMandateError, OverAllocationError):
        return
    mandate.activate()
    stores.mandates[typed_mission_id] = mandate
    funding = Account(
        id=AccountId(ids.new_id()),
        mission_id=typed_mission_id,
        pool_id=None,
        kind=AccountKind.FUNDING,
        currency=USD,
    )
    stores.funding_accounts[typed_mission_id] = funding
    for kind, amount in (
        (PoolKind.BENCHMARK, mandate.pool_benchmark),
        (PoolKind.PURCHASE, mandate.pool_purchase),
        (PoolKind.CONTINGENCY, mandate.pool_contingency),
    ):
        pool = BudgetPool.open(ids, typed_mission_id, kind)
        stores.pools[pool.id] = pool
        if amount.is_positive:
            stores.journals.append(
                pool.allocate(funding, amount, f"allocate:{typed_mission_id}:{kind}")
            )


def make_harness(  # noqa: PLR0913 - one explicit knob per graph-path concern
    stores: Stores | None = None,
    *,
    soft_threshold_minor: int | None = None,
    envelope: dict[str, object] | None = None,
    candidates: tuple[ProviderCandidate, ...] = CANDIDATES,
    evidence_planning_mode: EvidencePlanningMode = EvidencePlanningMode.PURCHASE_FRESH,
    seed: bool = True,
    mission_id: str = GRAPH_MISSION,
) -> GraphHarness:
    stores = stores if stores is not None else Stores()
    resolved_envelope = envelope if envelope is not None else demo_envelope()
    ids = SequentialIds(start=0x7000)
    if seed:
        seed_agent(stores, mission_id)
        seed_compiled_mission(stores, ids, resolved_envelope, mission_id)
    clock = AdvancingClock()
    publisher = RecordingPublisher()
    factory = uow_factory(stores)
    card_rail = ScopedCardRailFake(stores, clock)
    x402 = GraphX402Fake(stores, clock)
    runner_port = GraphAuditionRunnerFake(stores, clock)
    provider_evidence = FakeProviderEvidenceQueries()
    x402_status = GraphX402StatusFake(stores)
    hidden_sets = FileHiddenSets.from_fixtures()
    audition_key = hidden_sets.answer_key("audition-set-v1")
    holdout_key = hidden_sets.answer_key("holdout-v1")
    x402.outcomes[EXACTFLOW_URL] = Receipt(
        amount=Money(5, USD),
        tx_hash="0xexact",
        payload=_wire_results(audition_key, 98),
    )
    x402.outcomes[BUDGETFLOW_URL] = Receipt(
        amount=Money(2, USD),
        tx_hash="0xbudget",
        payload=_wire_results(audition_key, 89),
    )
    runner_port.outcomes["audition-set-v1"] = AuditionLabels(
        labels=_predicted(audition_key, 96), latency_ms=1200
    )
    runner_port.outcomes["holdout-v1"] = AuditionLabels(
        labels=_predicted(holdout_key, 241), latency_ms=161_000
    )
    config = MissionConfig(
        agent_id=AGENT,
        provider_docs=("doc-exactflow", "doc-budgetflow", "doc-legacybatch"),
        dataset_ref="audition-set-v1",
        holdout_ref="holdout-v1",
        scoring=SCORING,
        minimum_evidence=2,
        estimated_audition_seconds=30,
        evidence_planning_mode=evidence_planning_mode,
    )
    rails = PaymentRailCatalog(
        (
            RainCardRailStrategy(card_rail, card_rail, RainCardPreparation(card_rail)),
            X402RailStrategy(x402, x402_status),
        )
    )
    container = GraphContainer(
        compile_mandate=CompileMandate(
            uow=factory,
            compiler=FakeMandateCompiler(resolved_envelope),
            ids=ids,
            clock=clock,
            publisher=publisher,
        ),
        discover_providers=DiscoverProviders(
            uow=factory, normalizer=FakeNormalizer(candidates), ids=ids, clock=clock
        ),
        plan_evidence=PlanEvidence(
            uow=factory,
            clock=clock,
            provider_evidence=provider_evidence,
            reuse_policy=EvidenceReusePolicy(),
        ),
        run_audition=RunAudition(
            uow=factory,
            x402=x402,
            runner=runner_port,
            hidden_sets=hidden_sets,
            ids=ids,
            clock=clock,
        ),
        assess_quorum=AssessQuorum(uow=factory, clock=clock),
        select_provider=SelectProvider(
            uow=factory,
            ids=ids,
            clock=clock,
            provider_evidence=provider_evidence,
            reuse_policy=EvidenceReusePolicy(),
        ),
        draft_buyer_proposal=DraftBuyerProposal(uow=factory, buyer=None),
        propose_payment=ProposePayment(uow=factory, clock=clock, publisher=publisher),
        authorize_and_reserve=AuthorizeAndReserve(
            uow=factory,
            engine=_engine(),
            ids=ids,
            clock=clock,
            publisher=publisher,
            policy_version="policy-v1",
            policy_hash="sha256:policy",
            trusted_providers=TRUSTED_PROVIDERS,
            soft_approval_threshold=(
                Money(soft_threshold_minor, USD) if soft_threshold_minor else None
            ),
        ),
        prepare_rail=PrepareRail(uow=factory, rails=rails, ids=ids, clock=clock),
        execute_payment=ExecutePayment(uow=factory, rails=rails, ids=ids, clock=clock),
        confirm_settlement=ConfirmSettlement(
            uow=factory,
            cards=card_rail,
            rails=rails,
            ids=ids,
            clock=clock,
            publisher=publisher,
        ),
        reconcile_rail_status=ReconcileRailStatus(
            uow=factory,
            rails=rails,
            confirm=ConfirmSettlement(
                uow=factory,
                cards=card_rail,
                rails=rails,
                ids=ids,
                clock=clock,
                publisher=publisher,
            ),
            compensate=Compensate(
                uow=factory,
                cards=card_rail,
                ids=ids,
                clock=clock,
                publisher=publisher,
                rollbacks=card_rail,
            ),
            ids=ids,
            clock=clock,
            publisher=publisher,
        ),
        compensate=Compensate(
            uow=factory,
            cards=card_rail,
            ids=ids,
            clock=clock,
            publisher=publisher,
            rollbacks=card_rail,
        ),
        card_probes=_RetirementProof(stores, card_rail),  # type: ignore[arg-type]  # graph-node structural fake
        verify_outcome=VerifyOutcome(
            uow=factory, runner=runner_port, hidden_sets=hidden_sets, clock=clock
        ),
        remediate_outcome=RemediateOutcome(uow=factory, clock=clock),
        record_injection_flags=RecordInjectionFlags(uow=factory, clock=clock),
        reconcile=Reconcile(uow=factory, clock=clock, publisher=publisher),
        freeze_agent=FreezeAgent(uow=factory, clock=clock, publisher=publisher),
        rails=rails,
        config=config,
    )
    return GraphHarness(
        stores=stores,
        clock=clock,
        publisher=publisher,
        card_rail=card_rail,
        x402=x402,
        runner_port=runner_port,
        provider_evidence=provider_evidence,
        x402_status=x402_status,
        container=container,
        locks=MemoryLocks(),
    )


def _engine():

    return PolicyEngine(
        rules=(
            merchant_allowlisted.evaluate,
            within_envelope.evaluate,
            pool_has_funds.evaluate,
            outside_mandate_scope.evaluate,
            task_linked.evaluate,
            no_recurring.evaluate,
            card_scope_valid.evaluate,
            agent_authority_active.evaluate,
            mandate_complete.evaluate,
        )
    )


def mission_input(
    *,
    attack: bool = False,
    flags: tuple[str, ...] = (),
    mission_id: str = GRAPH_MISSION,
) -> MissionState:
    return initial_mission_state(
        mission_id,
        attack_simulation=attack,
        injection_flags=(flags if flags or not attack else ("embedded_payment_instruction",)),
    )


def config_for(mission_id: str = GRAPH_MISSION) -> RunnableConfig:
    return {"configurable": {"thread_id": mission_id}}


async def run_collecting(graph, graph_input, mission_id: str = GRAPH_MISSION):
    """Run via updates-streaming; return (visited node names, final state values)."""
    visited: list[str] = []
    async for chunk in graph.astream(
        graph_input, config_for(mission_id), stream_mode="updates", durability="sync"
    ):
        visited.extend(name for name in chunk if name != "__interrupt__")
    snapshot = await graph.aget_state(config_for(mission_id))
    return visited, snapshot.values


@pytest.fixture
def harness() -> GraphHarness:
    return make_harness()
