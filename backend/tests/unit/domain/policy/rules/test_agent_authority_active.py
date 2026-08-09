"""AgentAuthorityActive: frozen agents and revoked grants cannot spend."""

from procuregraph.domain.policy.rules.agent_authority_active import (
    AGENT_AUTHORITY_INACTIVE,
    evaluate,
)
from procuregraph.domain.policy.verdict import Severity
from tests.unit.domain.policy.conftest import make_context


def test_an_active_agent_with_a_live_grant_passes() -> None:
    assert evaluate(make_context()).passed


def test_a_frozen_agent_fails() -> None:
    result = evaluate(make_context(agent_frozen=True))
    assert result.reasons == (AGENT_AUTHORITY_INACTIVE,)
    assert result.severity is Severity.SECURITY


def test_a_revoked_grant_fails() -> None:
    result = evaluate(make_context(grant_revoked=True))
    assert result.reasons == (AGENT_AUTHORITY_INACTIVE,)
