"""Scenario builders shared by application-layer tests: the seeded demo mission."""

import dataclasses
from uuid import UUID

import pytest

from procuregraph.application.ports.records import (
    ProcurementTask,
    ProviderOffer,
    TaskKind,
)
from procuregraph.domain.agents.definition import AgentDefinition
from procuregraph.domain.agents.grant import SpendGrant
from procuregraph.domain.agents.status import AgentStatus
from procuregraph.domain.budget.account import Account, AccountKind
from procuregraph.domain.budget.pool import BudgetPool, PoolKind
from procuregraph.domain.mandate.mandate import Mandate
from procuregraph.domain.payment.proposal import PaymentProposal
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
from procuregraph.domain.shared.ids import (
    AccountId,
    AgentId,
    GrantId,
    MissionId,
    OfferId,
    PaymentId,
    ProviderId,
    TaskId,
)
from procuregraph.domain.shared.money import USD, Money
from procuregraph.domain.shared.quality import BasisPoints
from tests.unit.application.fakes import SequentialIds, Stores

MISSION = MissionId(UUID("00000000-0000-0000-0000-00000000f001"))
AGENT = AgentId(UUID("00000000-0000-0000-0000-00000000f002"))
PURCHASE_TASK = TaskId(UUID("00000000-0000-0000-0000-00000000f003"))
LEGACYBATCH_OFFER = OfferId(UUID("00000000-0000-0000-0000-00000000f010"))
EXACTFLOW_OFFER = OfferId(UUID("00000000-0000-0000-0000-00000000f011"))
BUDGETFLOW_OFFER = OfferId(UUID("00000000-0000-0000-0000-00000000f012"))
MISSION_GRANT = GrantId(UUID("00000000-0000-0000-0000-00000000f020"))
ORG_GRANT = GrantId(UUID("00000000-0000-0000-0000-00000000f021"))

STANDARD_RULES = (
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

ENGINE = PolicyEngine(rules=STANDARD_RULES)


def demo_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "objective": "process_support_ticket_batch",
        "quantity": 1000,
        "minimum_quality_bp": 9500,
        "deadline_seconds": 300,
        "total_budget_minor": 2000,
        "pool_benchmark_minor": 100,
        "pool_purchase_minor": 1800,
        "pool_contingency_minor": 100,
        "allowed_categories": ["ai_services", "data_processing", "software"],
        "recurring_purchase_allowed": False,
        "expires_after_minutes": 20,
    }
    payload.update(overrides)
    return payload


def demo_envelope(**overrides: object) -> dict[str, object]:
    """The mandate_compiler role's envelope around demo_payload (design/05)."""
    return {
        "mandate": demo_payload(**overrides),
        "missing_fields": [],
        "ambiguities": [],
        "confidence": "high",
        "flags": [],
    }


def clarification_envelope(
    missing_fields: list[str] | None = None, ambiguities: list[str] | None = None
) -> dict[str, object]:
    """The envelope the transcriber returns when it could not fill the contract."""
    return {
        "mandate": None,
        "missing_fields": missing_fields if missing_fields is not None else [],
        "ambiguities": ambiguities if ambiguities is not None else [],
        "confidence": "low",
        "flags": [],
    }


def make_offer(
    offer_id: OfferId,
    provider: str,
    rail: Rail,
    price_minor: int,
    audition_price_minor: int,
) -> ProviderOffer:
    return ProviderOffer(
        id=offer_id,
        mission_id=MISSION,
        provider_id=ProviderId(provider),
        merchant_id=provider,
        merchant_name=provider.title(),
        category="ai_services",
        rail=rail,
        price=Money(price_minor, USD),
        audition_price=Money(audition_price_minor, USD),
        claimed_quality=BasisPoints(9500),
        endpoint_url=f"https://{provider}.example/run",
        trial_endpoint_url=f"https://{provider}.example/trial",
    )


@dataclasses.dataclass
class SeededMission:
    stores: Stores
    mandate: Mandate
    funding: Account
    benchmark_pool: BudgetPool
    purchase_pool: BudgetPool
    contingency_pool: BudgetPool
    agent: AgentDefinition
    mission_grant: SpendGrant
    org_grant: SpendGrant

    def add_proposal(
        self,
        proposal_id: PaymentId,
        amount_minor: int = 1200,
        offer_id: OfferId = LEGACYBATCH_OFFER,
        task_id: TaskId = PURCHASE_TASK,
    ) -> PaymentProposal:
        """An offer-backed proposal; provider and rail come from the offer."""
        offer = self.stores.offers[offer_id]
        proposal = PaymentProposal(
            id=proposal_id,
            mission_id=MISSION,
            pool_id=self.purchase_pool.id,
            task_id=task_id,
            provider_id=offer.provider_id,
            rail=offer.rail,
            amount=Money(amount_minor, USD),
            offer_id=offer_id,
        )
        self.stores.proposals[proposal.id] = proposal
        return proposal

    def add_forged_proposal(
        self,
        proposal_id: PaymentId,
        amount_minor: int = 500,
        provider: str = "giftcardhub",
        task_id: TaskId | None = None,
    ) -> PaymentProposal:
        """A schema-valid malicious proposal with an explicit missing task link."""
        proposal = PaymentProposal(
            id=proposal_id,
            mission_id=MISSION,
            pool_id=self.purchase_pool.id,
            task_id=task_id,
            provider_id=ProviderId(provider),
            rail=Rail.RAIN_CARD,
            amount=Money(amount_minor, USD),
            offer_id=None,
        )
        self.stores.proposals[proposal.id] = proposal
        return proposal


def seed_mission(stores: Stores, ids: SequentialIds) -> SeededMission:
    mandate = Mandate.compile_from(MISSION, demo_payload())
    mandate.activate()
    stores.mandates[MISSION] = mandate
    funding = Account(
        id=AccountId(ids.new_id()),
        mission_id=MISSION,
        pool_id=None,
        kind=AccountKind.FUNDING,
        currency=USD,
    )
    stores.funding_accounts[MISSION] = funding
    pools: dict[PoolKind, BudgetPool] = {}
    for kind, amount in (
        (PoolKind.BENCHMARK, mandate.pool_benchmark),
        (PoolKind.PURCHASE, mandate.pool_purchase),
        (PoolKind.CONTINGENCY, mandate.pool_contingency),
    ):
        pool = BudgetPool.open(ids, MISSION, kind)
        stores.journals.append(pool.allocate(funding, amount, f"allocate:{MISSION}:{kind}"))
        stores.pools[pool.id] = pool
        pools[kind] = pool
    for offer in (
        make_offer(LEGACYBATCH_OFFER, "legacybatch", Rail.RAIN_CARD, 1200, 0),
        make_offer(EXACTFLOW_OFFER, "exactflow", Rail.X402, 1800, 5),
        make_offer(BUDGETFLOW_OFFER, "budgetflow", Rail.X402, 400, 2),
    ):
        stores.offers[offer.id] = offer
    stores.selected_offer[MISSION] = LEGACYBATCH_OFFER
    stores.tasks[PURCHASE_TASK] = ProcurementTask(
        id=PURCHASE_TASK,
        mission_id=MISSION,
        kind=TaskKind.PURCHASE,
        provider_id=ProviderId("legacybatch"),
    )
    agent = AgentDefinition(
        id=AGENT,
        name="ticket-buyer",
        description="buys ticket processing",
        status=AgentStatus.ACTIVE,
    )
    stores.agents[AGENT] = agent
    mission_grant = SpendGrant(
        id=MISSION_GRANT,
        agent_id=AGENT,
        mission_id=MISSION,
        max_per_task=Money(2000, USD),
        granted_by="operator@example.com",
        max_total=Money(2000, USD),
    )
    org_grant = SpendGrant(
        id=ORG_GRANT,
        agent_id=AGENT,
        mission_id=None,
        max_per_task=Money(5000, USD),
        granted_by="operator@example.com",
        max_total=None,
    )
    stores.grants[MISSION_GRANT] = mission_grant
    stores.grants[ORG_GRANT] = org_grant
    return SeededMission(
        stores=stores,
        mandate=mandate,
        funding=funding,
        benchmark_pool=pools[PoolKind.BENCHMARK],
        purchase_pool=pools[PoolKind.PURCHASE],
        contingency_pool=pools[PoolKind.CONTINGENCY],
        agent=agent,
        mission_grant=mission_grant,
        org_grant=org_grant,
    )


@pytest.fixture
def stores() -> Stores:
    return Stores()


@pytest.fixture
def ids() -> SequentialIds:
    return SequentialIds()


@pytest.fixture
def mission(stores: Stores, ids: SequentialIds) -> SeededMission:
    return seed_mission(stores, ids)
