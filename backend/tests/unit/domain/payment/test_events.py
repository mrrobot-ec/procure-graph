"""Payment events are frozen records with stable event types."""

from procuregraph.domain.payment.events import (
    PaymentCompensated,
    PaymentFailed,
    PaymentProposed,
    PaymentSettled,
    SettlementUnknown,
)
from procuregraph.domain.shared.money import Money
from tests.unit.domain.payment.conftest import ATTEMPT, MISSION, PROPOSAL_ID


def test_event_types_are_stable_ledger_vocabulary() -> None:
    assert PaymentProposed.event_type == "payment_proposed"
    assert PaymentSettled.event_type == "payment_settled"
    assert PaymentFailed.event_type == "payment_failed"
    assert SettlementUnknown.event_type == "settlement_unknown"
    assert PaymentCompensated.event_type == "payment_compensated"


def test_events_carry_their_facts() -> None:
    assert PaymentProposed(MISSION, PROPOSAL_ID, Money(500, "USD")).amount == Money(500, "USD")
    assert PaymentSettled(MISSION, PROPOSAL_ID, ATTEMPT).attempt_id == ATTEMPT
    assert PaymentFailed(MISSION, PROPOSAL_ID, ATTEMPT).proposal_id == PROPOSAL_ID
    assert SettlementUnknown(MISSION, PROPOSAL_ID, ATTEMPT).mission_id == MISSION
    assert PaymentCompensated(MISSION, PROPOSAL_ID).proposal_id == PROPOSAL_ID
