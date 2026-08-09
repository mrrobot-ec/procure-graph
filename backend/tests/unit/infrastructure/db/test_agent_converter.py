from procuregraph.infrastructure.db import agent_converter
from tests.unit.infrastructure.db.conftest import agent, prompt


def test_agent_round_trip_with_optional_prompt() -> None:
    source = agent()
    assert agent_converter.to_domain(agent_converter.from_domain(source)) == source
    source.active_prompt_version_id = prompt().id
    assert agent_converter.to_domain(agent_converter.from_domain(source)) == source
