"""PromptGeneratorPort: sections only — the boilerplate is never generated."""

import dataclasses

from procuregraph.application.ports.prompt_generator import (
    CandidateSections,
    PromptGeneratorPort,
    PromptSpec,
)
from tests.unit.application.fakes import FakePromptGenerator

SECTIONS = CandidateSections(role="r", context="c", instructions="i", examples=("e1",))


async def test_the_fake_satisfies_the_protocol() -> None:
    generator: PromptGeneratorPort = FakePromptGenerator(SECTIONS)
    sections = await generator.generate(PromptSpec(agent_name="a", description="d", rules=("r1",)))
    assert sections == SECTIONS
    assert {f.name for f in dataclasses.fields(sections)} == {
        "role",
        "context",
        "instructions",
        "examples",
    }
