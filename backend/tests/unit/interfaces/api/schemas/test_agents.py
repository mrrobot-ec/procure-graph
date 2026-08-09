"""Agent schema patch and integer progress constraints."""

import pytest
from pydantic import ValidationError

from procuregraph.interfaces.api.schemas.agents import AgentUpdateRequest


def test_non_empty_agent_patch_validates() -> None:
    assert AgentUpdateRequest(name="reviewer").name == "reviewer"


def test_empty_agent_patch_is_rejected() -> None:
    with pytest.raises(ValidationError, match="at least one field"):
        AgentUpdateRequest()
