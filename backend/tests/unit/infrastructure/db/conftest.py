"""Domain samples shared by DB anti-corruption tests."""

from datetime import UTC, datetime
from uuid import UUID

from procuregraph.application.ports.records import ProviderOffer
from procuregraph.domain.agents.definition import AgentDefinition
from procuregraph.domain.agents.grant import SpendGrant
from procuregraph.domain.agents.prompt_version import PromptVersion
from procuregraph.domain.budget.account import Account, AccountKind
from procuregraph.domain.budget.pool import BudgetPool, PoolKind
from procuregraph.domain.mandate.mandate import Mandate
from procuregraph.domain.mandate.status import MandateStatus
from procuregraph.domain.payment.proposal import PaymentProposal
from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.shared.ids import (
    AccountId,
    AgentId,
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
from procuregraph.domain.shared.quality import BasisPoints
from tests.unit.domain.budget.conftest import SequentialIds

NOW = datetime(2026, 8, 4, 12, tzinfo=UTC)


def uid(value: int) -> UUID:
    return UUID(int=value)


def mandate() -> Mandate:
    return Mandate(
        id=MissionId(uid(1)),
        objective="buy verified inference",
        quantity=2,
        minimum_quality=BasisPoints(9_000),
        deadline_seconds=60,
        budget=Money(10_000, USD),
        pool_benchmark=Money(1_000, USD),
        pool_purchase=Money(8_000, USD),
        pool_contingency=Money(1_000, USD),
        allowed_categories=("inference",),
        recurring_purchase_allowed=False,
        expires_after_minutes=20,
        status=MandateStatus.ACTIVE,
    )


def pool() -> BudgetPool:
    result = BudgetPool.open(SequentialIds(start=10), mandate().id, PoolKind.PURCHASE)
    result.allocate(
        # A mission-level funding account from a second deterministic id stream.
        Account(
            id=AccountId(uid(9)),
            mission_id=mandate().id,
            pool_id=None,
            kind=AccountKind.FUNDING,
            currency=USD,
        ),
        Money(8_000, USD),
        "allocate:test",
    )
    return result


def proposal() -> PaymentProposal:
    return PaymentProposal(
        id=PaymentId(uid(20)),
        mission_id=mandate().id,
        pool_id=PoolId(uid(10)),
        task_id=TaskId(uid(21)),
        provider_id=ProviderId("provider-a"),
        rail=Rail.X402,
        amount=Money(1_800, USD),
        offer_id=OfferId(uid(22)),
    )


def offer() -> ProviderOffer:
    return ProviderOffer(
        id=OfferId(uid(22)),
        mission_id=mandate().id,
        provider_id=ProviderId("provider-a"),
        merchant_id="merchant-a",
        merchant_name="Provider A",
        category="inference",
        rail=Rail.X402,
        price=Money(1_800, USD),
        audition_price=Money(5, USD),
        claimed_quality=BasisPoints(9_100),
        endpoint_url="https://provider.test/pay",
        trial_endpoint_url="https://provider.test/trial",
        recurring_terms=False,
    )


def agent() -> AgentDefinition:
    return AgentDefinition(id=AgentId(uid(30)), name="buyer", description="buys", rules=("verify",))


def prompt() -> PromptVersion:
    return PromptVersion(
        id=PromptVersionId(uid(31)),
        agent_id=agent().id,
        version=1,
        content="system prompt",
        content_hash="content",
        boilerplate_hash="boilerplate",
        gated_at=NOW,
    )


def grant() -> SpendGrant:
    return SpendGrant(
        id=GrantId(uid(32)),
        agent_id=agent().id,
        mission_id=mandate().id,
        max_per_task=Money(2_000, USD),
        max_total=Money(8_000, USD),
        granted_by="owner",
        revoked_at=NOW,
    )
