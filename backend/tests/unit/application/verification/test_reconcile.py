"""reconcile: the closing invariant check completes or fails the mission."""

from procuregraph.application.verification.reconcile import Reconcile, ReconcileCommand
from procuregraph.domain.mandate.events import MandateCompleted, MandateFailed
from procuregraph.domain.mandate.status import MandateStatus
from procuregraph.domain.shared.ids import PaymentId
from procuregraph.domain.shared.money import Money
from tests.unit.application.conftest import MISSION, SeededMission
from tests.unit.application.fakes import (
    FixedClock,
    RecordingPublisher,
    Stores,
    uow_factory,
)
from tests.unit.application.payment.conftest import PROPOSAL


def make_handler(stores: Stores) -> tuple[Reconcile, RecordingPublisher]:
    publisher = RecordingPublisher()
    handler = Reconcile(uow=uow_factory(stores), clock=FixedClock(), publisher=publisher)
    return handler, publisher


async def test_a_clean_mission_completes_with_matching_totals(
    stores: Stores, mission: SeededMission
) -> None:
    mission.purchase_pool.reserve(Money(1200, "USD"), "res", PaymentId(PROPOSAL))
    mission.purchase_pool.commit(Money(1200, "USD"), "com", PaymentId(PROPOSAL))
    handler, publisher = make_handler(stores)
    result = await handler.execute(ReconcileCommand(mission_id=MISSION))
    assert result.completed
    assert result.discrepancies == ()
    assert result.total_spent_minor == 1200
    assert result.total_remaining_minor == 800
    assert mission.mandate.status is MandateStatus.COMPLETED
    assert stores.ledger_types(MISSION) == ["mission.completed"]
    assert isinstance(publisher.published[0], MandateCompleted)


async def test_an_outstanding_reservation_is_a_discrepancy_and_fails_the_mission(
    stores: Stores, mission: SeededMission
) -> None:
    mission.purchase_pool.reserve(Money(500, "USD"), "res", PaymentId(PROPOSAL))
    handler, publisher = make_handler(stores)
    result = await handler.execute(ReconcileCommand(mission_id=MISSION))
    assert not result.completed
    assert result.discrepancies == ("pool purchase: reservation still outstanding",)
    assert mission.mandate.status is MandateStatus.FAILED
    assert isinstance(publisher.published[0], MandateFailed)


async def test_a_balance_divergence_is_reported(stores: Stores, mission: SeededMission) -> None:
    mission.purchase_pool.available_balance = Money(1, "USD")
    handler, _ = make_handler(stores)
    result = await handler.execute(ReconcileCommand(mission_id=MISSION))
    assert not result.completed
    assert result.discrepancies == ("pool purchase: balances diverge from allocation",)
