"""AgentDefinition: lifecycle intents, gated-prompt activation, no spend authority."""

import dataclasses

import pytest

from procuregraph.domain.agents.definition import AgentDefinition
from procuregraph.domain.agents.errors import (
    ActivationBlockedError,
    InvalidAgentTransitionError,
)
from procuregraph.domain.agents.status import AgentStatus
from tests.unit.domain.agents.conftest import (
    GATE_INSTANT,
    OTHER_AGENT,
    make_agent,
    make_prompt,
)


class TestLifecycle:
    def test_a_new_agent_starts_draft_with_no_active_prompt(self) -> None:
        agent = make_agent()
        assert agent.status is AgentStatus.DRAFT
        assert agent.active_prompt_version_id is None

    def test_evaluation_round_trips_to_draft(self) -> None:
        agent = make_agent()
        agent.begin_evaluation()
        assert agent.status is AgentStatus.EVALUATING
        agent.end_evaluation()
        assert agent.status is AgentStatus.DRAFT

    def test_activation_requires_a_gated_prompt(self) -> None:
        agent = make_agent()
        with pytest.raises(ActivationBlockedError):
            agent.activate(make_prompt())
        assert agent.status is AgentStatus.DRAFT

    def test_activation_with_a_gated_prompt_pins_the_version(self) -> None:
        agent = make_agent()
        gated = make_prompt().gate(GATE_INSTANT)
        agent.activate(gated)
        assert agent.status is AgentStatus.ACTIVE
        assert agent.active_prompt_version_id == gated.id

    def test_activation_refuses_another_agents_prompt(self) -> None:
        agent = make_agent()
        foreign = make_prompt(agent_id=OTHER_AGENT).gate(GATE_INSTANT)
        with pytest.raises(ActivationBlockedError):
            agent.activate(foreign)

    def test_freeze_and_human_reactivation(self) -> None:
        agent = make_agent()
        agent.activate(make_prompt().gate(GATE_INSTANT))
        agent.freeze()
        assert agent.status is AgentStatus.FROZEN
        agent.reactivate()
        assert agent.status is AgentStatus.ACTIVE

    def test_reactivation_without_a_pinned_version_is_blocked(self) -> None:
        agent = make_agent()
        with pytest.raises(ActivationBlockedError):
            agent.reactivate()

    def test_freezing_a_draft_agent_is_illegal(self) -> None:
        with pytest.raises(InvalidAgentTransitionError):
            make_agent().freeze()


class TestNoSpendAuthority:
    def test_the_aggregate_carries_no_money_fields(self) -> None:
        field_types = {field.name: field.type for field in dataclasses.fields(AgentDefinition)}
        assert "Money" not in str(field_types)
        assert set(field_types) == {
            "id",
            "name",
            "description",
            "rules",
            "status",
            "active_prompt_version_id",
        }


class TestIdentity:
    def test_agents_compare_by_id(self) -> None:
        assert make_agent() == make_agent()
        assert make_agent() != make_agent(uid=OTHER_AGENT)
        assert make_agent() != "not-an-agent"
        assert hash(make_agent()) == hash(make_agent())
