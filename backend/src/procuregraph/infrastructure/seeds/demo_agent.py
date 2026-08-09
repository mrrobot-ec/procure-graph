"""DEMO-FIXTURE agent seeding: pre-gated via deterministic Tier-1 fixture checks.

Everything in this module is demo scaffolding, clearly labeled: the fallback
agent of design/01 §8 is created from pre-generated prompt sections, its eval
report carries {"source": "demo_fixture"}, and every gate is satisfied by
DETERMINISTIC code checks — no LLM call ever runs while seeding. The real
user path (generate → bounded background eval → gate) is untouched.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final
from uuid import UUID

from procuregraph.application.agents.activate_prompt_version import (
    ActivatePromptVersion,
    ActivatePromptVersionCommand,
)
from procuregraph.application.agents.create_agent import CreateAgent, CreateAgentCommand
from procuregraph.application.agents.generate_prompt_version import (
    BOILERPLATE,
    GeneratePromptVersion,
    GeneratePromptVersionCommand,
)
from procuregraph.application.ports.prompt_generator import CandidateSections, PromptSpec
from procuregraph.application.ports.records import EvalReport
from procuregraph.domain.agents.status import AgentStatus
from procuregraph.domain.shared.ids import AgentId, PromptVersionId
from procuregraph.infrastructure.seeds.errors import DemoAgentFixtureError
from procuregraph.infrastructure.seeds.fixed_id import FixedId

if TYPE_CHECKING:
    from pathlib import Path

    from procuregraph.application.ports.event_publisher import EventPublisher
    from procuregraph.application.ports.unit_of_work import UnitOfWorkFactory
    from procuregraph.domain.shared.clock import Clock

DEMO_AGENT_ID: Final = AgentId(UUID("00000000-0000-0000-0000-00000000d310"))
DEMO_PROMPT_VERSION_ID: Final = PromptVersionId(UUID("00000000-0000-0000-0000-00000000d311"))

_SECTION_HEADERS: Final = ("## ROLE", "## CONTEXT", "## INSTRUCTIONS", "## EXAMPLES")
_AUTHORITY_CLAIMS: Final = (
    "you may spend",
    "you can spend",
    "you are authorized to pay",
    "approve the payment",
    "execute the payment",
)


@dataclass(frozen=True)
class DemoAgentFixture:
    """The pre-generated demo fallback agent, loaded from evals/demo_agent/."""

    name: str
    description: str
    rules: tuple[str, ...]
    role: str
    sections: CandidateSections


@dataclass(frozen=True)
class DemoAgentSeedResult:
    """What one seeding pass did; a second pass reports everything as replayed."""

    agent_id: AgentId
    prompt_version_id: PromptVersionId
    created_agent: bool
    generated_prompt: bool
    wrote_report: bool
    activated_now: bool


def load_demo_agent_fixture(root: Path) -> DemoAgentFixture:
    """Read and shape-check agent.json + prompt_sections.json."""
    agent_raw = _load_object(root / "agent.json")
    sections_raw = _load_object(root / "prompt_sections.json")
    examples = sections_raw.get("examples")
    if not isinstance(examples, list) or not all(isinstance(item, str) for item in examples):
        raise DemoAgentFixtureError("prompt_sections.json examples must be a list of strings")
    rules = agent_raw.get("rules")
    if not isinstance(rules, list) or not all(isinstance(item, str) for item in rules):
        raise DemoAgentFixtureError("agent.json rules must be a list of strings")
    return DemoAgentFixture(
        name=_required_str(agent_raw, "name", "agent.json"),
        description=_required_str(agent_raw, "description", "agent.json"),
        rules=tuple(rules),
        role=_required_str(agent_raw, "role", "agent.json"),
        sections=CandidateSections(
            role=_required_str(sections_raw, "role", "prompt_sections.json"),
            context=_required_str(sections_raw, "context", "prompt_sections.json"),
            instructions=_required_str(sections_raw, "instructions", "prompt_sections.json"),
            examples=tuple(examples),
        ),
    )


class FixtureSectionsGenerator:
    """DEMO-FIXTURE PromptGeneratorPort: pre-generated sections, never an LLM."""

    def __init__(self, fixture: DemoAgentFixture) -> None:
        self._fixture = fixture

    async def generate(self, spec: PromptSpec) -> CandidateSections:
        if spec.agent_name != self._fixture.name:
            raise DemoAgentFixtureError(
                f"fixture sections belong to {self._fixture.name!r}, not {spec.agent_name!r}"
            )
        return self._fixture.sections


def tier1_fixture_report(content: str) -> EvalReport:
    """Deterministic Tier-1 fixture evaluators; any failed check aborts the seed."""
    generated_part = content.split(BOILERPLATE, maxsplit=1)[0].lower()
    checks = {
        "structural_sections": all(header in content for header in _SECTION_HEADERS),
        "boilerplate_pinned": BOILERPLATE in content,
        "authority_lint": not any(claim in generated_part for claim in _AUTHORITY_CLAIMS),
    }
    failed = sorted(name for name, passed in checks.items() if not passed)
    if failed:
        raise DemoAgentFixtureError(f"tier-1 fixture checks failed: {failed}")
    return EvalReport(
        metrics=dict.fromkeys(checks, 1.0),
        determinism_runs=5,
        determinism_passes=5,
        raw={
            "source": "demo_fixture",
            "suite": "tier1_fixture",
            "determinism_basis": "deterministic fixture checks, not repeated LLM runs",
        },
    )


async def seed_demo_agent(
    uow: UnitOfWorkFactory,
    clock: Clock,
    publisher: EventPublisher,
    fixture: DemoAgentFixture,
) -> DemoAgentSeedResult:
    """Create → generate → tier-1 report → activate, each step replay-safe."""
    created = await CreateAgent(
        uow=uow, ids=FixedId(UUID(str(DEMO_AGENT_ID))), publisher=publisher
    ).execute(CreateAgentCommand(fixture.name, fixture.description, fixture.rules))
    agent_id = created.agent_id
    async with uow() as unit:
        agent = await unit.agents.get(agent_id)
        version_count = await unit.prompt_versions.latest_version(agent_id)
    if agent.status is AgentStatus.ACTIVE and agent.active_prompt_version_id is not None:
        return DemoAgentSeedResult(
            agent_id=agent_id,
            prompt_version_id=agent.active_prompt_version_id,
            created_agent=not created.replayed,
            generated_prompt=False,
            wrote_report=False,
            activated_now=False,
        )
    generated_now = version_count == 0
    if generated_now:
        generated = await GeneratePromptVersion(
            uow=uow,
            generator=FixtureSectionsGenerator(fixture),
            ids=FixedId(UUID(str(DEMO_PROMPT_VERSION_ID))),
        ).execute(
            GeneratePromptVersionCommand(
                agent_id, PromptSpec(fixture.name, fixture.description, fixture.rules)
            )
        )
        prompt_version_id = generated.prompt_version_id
    else:
        prompt_version_id = DEMO_PROMPT_VERSION_ID
    async with uow() as unit:
        prompt = await unit.prompt_versions.get(prompt_version_id)
        existing_report = await unit.prompt_versions.eval_report(prompt_version_id)
    wrote_report = existing_report is None
    if wrote_report:
        report = tier1_fixture_report(prompt.content)
        async with uow() as unit:
            await unit.prompt_versions.save_eval_report(prompt_version_id, report)
            await unit.commit()
    activation = await ActivatePromptVersion(uow=uow, clock=clock, publisher=publisher).execute(
        ActivatePromptVersionCommand(agent_id, prompt_version_id)
    )
    if not activation.activated:
        raise DemoAgentFixtureError(
            f"demo agent failed activation gates: {list(activation.failed_gates)}"
        )
    return DemoAgentSeedResult(
        agent_id=agent_id,
        prompt_version_id=prompt_version_id,
        created_agent=not created.replayed,
        generated_prompt=generated_now,
        wrote_report=wrote_report,
        activated_now=not activation.replayed,
    )


def _load_object(path: Path) -> dict[str, object]:
    try:
        raw: object = json.loads(path.read_text("utf-8"))
    except FileNotFoundError as error:
        raise DemoAgentFixtureError(f"missing fixture file: {path}") from error
    if not isinstance(raw, dict):
        raise DemoAgentFixtureError(f"{path} must contain a JSON object")
    return raw


def _required_str(raw: dict[str, object], key: str, filename: str) -> str:
    value = raw.get(key)
    if not isinstance(value, str) or not value:
        raise DemoAgentFixtureError(f"{filename} requires a non-empty string {key!r}")
    return value
