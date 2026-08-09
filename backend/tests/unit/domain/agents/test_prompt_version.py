"""PromptVersion immutability and one-shot gating."""

import dataclasses

import pytest

from procuregraph.domain.agents.errors import AlreadyGatedError, InvalidPromptVersionError
from tests.unit.domain.agents.conftest import GATE_INSTANT, make_prompt


def test_a_new_version_is_ungated() -> None:
    prompt = make_prompt()
    assert not prompt.is_gated
    assert prompt.gated_at is None


def test_the_record_is_immutable() -> None:
    prompt = make_prompt()
    with pytest.raises(dataclasses.FrozenInstanceError):
        prompt.content = "changed"  # type: ignore[misc]  # mutation intentionally verifies frozen-state rejection


def test_gating_returns_a_stamped_copy_and_leaves_the_original_untouched() -> None:
    prompt = make_prompt()
    gated = prompt.gate(GATE_INSTANT)
    assert gated.is_gated
    assert gated.gated_at == GATE_INSTANT
    assert gated.content == prompt.content
    assert not prompt.is_gated


def test_a_second_gate_stamp_is_refused() -> None:
    gated = make_prompt().gate(GATE_INSTANT)
    with pytest.raises(AlreadyGatedError):
        gated.gate(GATE_INSTANT)


@pytest.mark.parametrize(
    "overrides",
    [
        {"version": 0},
        {"content": ""},
        {"content_hash": ""},
        {"boilerplate_hash": ""},
    ],
    ids=["version", "content", "content_hash", "boilerplate_hash"],
)
def test_structurally_invalid_versions_are_rejected(overrides: dict[str, object]) -> None:
    valid = make_prompt()
    with pytest.raises(InvalidPromptVersionError):
        dataclasses.replace(valid, **overrides)  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
