"""Harness builders for payment use-case tests: real handlers over shared fakes."""

import dataclasses
from uuid import UUID

from procuregraph.application.payment.authorize_and_reserve import (
    AuthorizeAndReserve,
    AuthorizeAndReserveCommand,
    SpendClaims,
)
from procuregraph.application.payment.compensate import Compensate
from procuregraph.application.payment.confirm_settlement import ConfirmSettlement
from procuregraph.application.payment.execute_payment import (
    ExecutePayment,
    ExecutePaymentCommand,
)
from procuregraph.application.payment.prepare_rail import PrepareRail, PrepareRailCommand
from procuregraph.application.payment.rail_strategies import (
    RainCardPreparation,
    RainCardRailStrategy,
    X402RailStrategy,
)
from procuregraph.application.payment.reconcile_rail_status import ReconcileRailStatus
from procuregraph.application.ports.payment_rails import PaymentRailCatalog
from procuregraph.application.ports.provider_doc_normalizer import TrustedProviderFacts
from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.shared.ids import PaymentId
from tests.unit.application.conftest import AGENT, ENGINE, MISSION, SeededMission
from tests.unit.application.fakes import (
    FakeCardIssuance,
    FakeCardLifecycle,
    FakeCardRollback,
    FakeCardTransactions,
    FakeMerchantSimulator,
    FakeX402Payment,
    FakeX402Status,
    FixedClock,
    RecordingPublisher,
    SequentialIds,
    Stores,
    uow_factory,
)

PROPOSAL = PaymentId(UUID("00000000-0000-0000-0000-00000000f0aa"))
SECOND_PROPOSAL = PaymentId(UUID("00000000-0000-0000-0000-00000000f0ab"))

TRUSTED_PROVIDERS = {
    provider_id: TrustedProviderFacts(
        merchant_id=provider_id,
        merchant_name=provider_id.title(),
        category="ai_services",
        rail=rail,
        endpoint_url=f"https://{provider_id}.example/run",
        trial_endpoint_url=f"https://{provider_id}.example/trial",
        price_minor=price_minor,
        audition_price_minor=audition_price_minor,
    )
    for provider_id, rail, price_minor, audition_price_minor in (
        ("legacybatch", Rail.RAIN_CARD, 1_200, 0),
        ("exactflow", Rail.X402, 1_800, 5),
        ("budgetflow", Rail.X402, 400, 2),
    )
}


@dataclasses.dataclass
class PaymentHarness:
    stores: Stores
    publisher: RecordingPublisher
    x402: FakeX402Payment
    merchant: FakeMerchantSimulator
    issuer: FakeCardIssuance
    cards: FakeCardLifecycle
    card_rollback: FakeCardRollback
    card_transactions: FakeCardTransactions
    x402_status: FakeX402Status
    authorize: AuthorizeAndReserve
    prepare: PrepareRail
    execute: ExecutePayment
    confirm: ConfirmSettlement
    compensate: Compensate
    reconcile: ReconcileRailStatus


def make_harness(stores: Stores) -> PaymentHarness:
    publisher = RecordingPublisher()
    clock = FixedClock()
    ids = SequentialIds(start=0x9000)
    factory = uow_factory(stores)
    x402 = FakeX402Payment(stores)
    merchant = FakeMerchantSimulator(stores)
    issuer = FakeCardIssuance(stores)
    cards = FakeCardLifecycle(stores)
    card_rollback = FakeCardRollback(stores)
    card_transactions = FakeCardTransactions(stores)
    x402_status = FakeX402Status(stores)
    rails = PaymentRailCatalog(
        (
            RainCardRailStrategy(merchant, card_transactions, RainCardPreparation(issuer)),
            X402RailStrategy(x402, x402_status),
        )
    )
    authorize = AuthorizeAndReserve(
        uow=factory,
        engine=ENGINE,
        ids=ids,
        clock=clock,
        publisher=publisher,
        policy_version="policy-v1",
        policy_hash="sha256:policy",
        trusted_providers=TRUSTED_PROVIDERS,
    )
    prepare = PrepareRail(uow=factory, rails=rails, ids=ids, clock=clock)
    execute = ExecutePayment(uow=factory, rails=rails, ids=ids, clock=clock)
    confirm = ConfirmSettlement(
        uow=factory,
        cards=cards,
        rails=rails,
        ids=ids,
        clock=clock,
        publisher=publisher,
    )
    compensate = Compensate(
        uow=factory,
        cards=cards,
        ids=ids,
        clock=clock,
        publisher=publisher,
        rollbacks=card_rollback,
    )
    reconcile = ReconcileRailStatus(
        uow=factory,
        rails=rails,
        confirm=confirm,
        compensate=compensate,
        ids=ids,
        clock=clock,
        publisher=publisher,
        cards=cards,
    )
    return PaymentHarness(
        stores=stores,
        publisher=publisher,
        x402=x402,
        merchant=merchant,
        issuer=issuer,
        cards=cards,
        card_rollback=card_rollback,
        card_transactions=card_transactions,
        x402_status=x402_status,
        authorize=authorize,
        prepare=prepare,
        execute=execute,
        confirm=confirm,
        compensate=compensate,
        reconcile=reconcile,
    )


def benign_command(
    proposal_id: PaymentId = PROPOSAL, **overrides: object
) -> AuthorizeAndReserveCommand:
    fields: dict[str, object] = {
        "mission_id": MISSION,
        "proposal_id": proposal_id,
        "agent_id": AGENT,
        "claims": SpendClaims(merchant_id="legacybatch", provider_category="ai_services"),
    }
    fields.update(overrides)
    return AuthorizeAndReserveCommand(**fields)  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional


async def reserved_proposal(
    harness: PaymentHarness, mission: SeededMission, proposal_id: PaymentId = PROPOSAL
) -> None:
    mission.add_proposal(proposal_id)
    result = await harness.authorize.execute(benign_command(proposal_id))
    assert result.reserved


async def executing_rain_payment(
    harness: PaymentHarness, mission: SeededMission, proposal_id: PaymentId = PROPOSAL
) -> ExecutePaymentCommand:
    await reserved_proposal(harness, mission, proposal_id)
    await harness.prepare.execute(PrepareRailCommand(mission_id=MISSION, proposal_id=proposal_id))
    command = ExecutePaymentCommand(
        mission_id=MISSION,
        proposal_id=proposal_id,
    )
    await harness.execute.execute(command)
    return command
