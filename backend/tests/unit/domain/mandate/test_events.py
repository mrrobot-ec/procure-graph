"""Mandate events are frozen records with stable event types."""

from procuregraph.domain.mandate.events import (
    MandateCompiled,
    MandateCompleted,
    MandateFailed,
    MandateFrozen,
    PoolsFunded,
)
from procuregraph.domain.shared.money import Money
from tests.unit.domain.mandate.conftest import MISSION


def test_event_types_are_stable_ledger_vocabulary() -> None:
    assert MandateCompiled.event_type == "mandate_compiled"
    assert PoolsFunded.event_type == "pools_funded"
    assert MandateCompleted.event_type == "mandate_completed"
    assert MandateFrozen.event_type == "mandate_frozen"
    assert MandateFailed.event_type == "mandate_failed"


def test_events_carry_their_facts() -> None:
    assert MandateCompiled(MISSION, Money(2000, "USD")).budget == Money(2000, "USD")
    assert PoolsFunded(MISSION, Money(2000, "USD")).mission_id == MISSION
    assert MandateCompleted(MISSION).mission_id == MISSION
    assert MandateFrozen(MISSION).mission_id == MISSION
    assert MandateFailed(MISSION).mission_id == MISSION
