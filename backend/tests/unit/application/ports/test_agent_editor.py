"""Agent editor command vocabulary."""

from procuregraph.application.ports.agent_editor import AgentEdit


def test_agent_edit_preserves_explicit_empty_rules() -> None:
    edit = AgentEdit(None, None, ())
    assert edit.rules == ()
