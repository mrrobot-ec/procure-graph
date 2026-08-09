"""Agent events are frozen records with stable event types."""

from uuid import UUID

from procuregraph.domain.agents.events import (
    AgentActivated,
    AgentCreated,
    AgentFrozen,
    PromptVersionGated,
    SpendGrantRevoked,
)
from procuregraph.domain.shared.ids import GrantId
from tests.unit.domain.agents.conftest import AGENT, VERSION_ID


def test_event_types_are_stable_ledger_vocabulary() -> None:
    assert AgentCreated.event_type == "agent_created"
    assert PromptVersionGated.event_type == "prompt_version_gated"
    assert AgentActivated.event_type == "agent_activated"
    assert AgentFrozen.event_type == "agent_frozen"
    assert SpendGrantRevoked.event_type == "spend_grant_revoked"


def test_events_carry_their_facts() -> None:
    assert AgentCreated(AGENT, "ticket-buyer").name == "ticket-buyer"
    assert PromptVersionGated(AGENT, VERSION_ID).prompt_version_id == VERSION_ID
    assert AgentActivated(AGENT, VERSION_ID).agent_id == AGENT
    assert AgentFrozen(AGENT).agent_id == AGENT
    grant_id = GrantId(UUID(int=0x60))
    assert SpendGrantRevoked(AGENT, grant_id).grant_id == grant_id
