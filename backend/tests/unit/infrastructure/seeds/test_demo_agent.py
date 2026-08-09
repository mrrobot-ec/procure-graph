"""DEMO-FIXTURE agent seeding: pre-gated deterministically, idempotent on re-run."""

import json
from pathlib import Path

import pytest

from procuregraph.application.agents.generate_prompt_version import BOILERPLATE
from procuregraph.application.ports.prompt_generator import PromptSpec
from procuregraph.application.ports.records import EvalReport
from procuregraph.domain.agents.definition import AgentDefinition
from procuregraph.domain.agents.prompt_version import PromptVersion
from procuregraph.domain.agents.status import AgentStatus
from procuregraph.infrastructure.seeds.demo_agent import (
    DEMO_AGENT_ID,
    DEMO_PROMPT_VERSION_ID,
    DemoAgentFixture,
    DemoAgentSeedResult,
    FixtureSectionsGenerator,
    load_demo_agent_fixture,
    seed_demo_agent,
    tier1_fixture_report,
)
from procuregraph.infrastructure.seeds.errors import DemoAgentFixtureError
from tests.unit.application.fakes import (
    FixedClock,
    RecordingPublisher,
    Stores,
    uow_factory,
)

REPO_ROOT = Path(__file__).resolve().parents[5]
FIXTURE_DIR = REPO_ROOT / "evals" / "demo_agent"


@pytest.fixture
def fixture() -> DemoAgentFixture:
    return load_demo_agent_fixture(FIXTURE_DIR)


def rendered_content(fixture: DemoAgentFixture) -> str:
    """The content shape generate_prompt_version renders, for partial-state tests."""
    sections = fixture.sections
    examples = "\n".join(f"- {example}" for example in sections.examples)
    return (
        f"## ROLE\n{sections.role}\n\n## CONTEXT\n{sections.context}\n\n"
        f"## INSTRUCTIONS\n{sections.instructions}\n\n## EXAMPLES\n{examples}"
        f"\n\n{BOILERPLATE}"
    )


async def run_seed(stores: Stores, fixture: DemoAgentFixture) -> DemoAgentSeedResult:
    return await seed_demo_agent(
        uow=uow_factory(stores),
        clock=FixedClock(),
        publisher=RecordingPublisher(),
        fixture=fixture,
    )


class TestFixtureLoading:
    def test_the_shipped_fixture_loads_and_is_labeled_demo(self, fixture: DemoAgentFixture) -> None:
        assert fixture.name == "demo-buyer"
        assert "DEMO-FIXTURE" in fixture.description
        assert fixture.role == "buyer"
        assert len(fixture.rules) == 3
        assert len(fixture.sections.examples) == 3

    def test_a_missing_fixture_file_is_a_fixture_error(self, tmp_path: Path) -> None:
        with pytest.raises(DemoAgentFixtureError, match="missing fixture file"):
            load_demo_agent_fixture(tmp_path)

    def test_a_non_object_fixture_is_a_fixture_error(self, tmp_path: Path) -> None:
        (tmp_path / "agent.json").write_text("[]", "utf-8")
        (tmp_path / "prompt_sections.json").write_text("{}", "utf-8")
        with pytest.raises(DemoAgentFixtureError, match="JSON object"):
            load_demo_agent_fixture(tmp_path)

    def test_malformed_examples_are_a_fixture_error(self, tmp_path: Path) -> None:
        (tmp_path / "agent.json").write_text(
            json.dumps({"name": "x", "description": "d", "rules": [], "role": "buyer"}), "utf-8"
        )
        (tmp_path / "prompt_sections.json").write_text(
            json.dumps({"role": "r", "context": "c", "instructions": "i", "examples": [1]}),
            "utf-8",
        )
        with pytest.raises(DemoAgentFixtureError, match="examples"):
            load_demo_agent_fixture(tmp_path)

    def test_malformed_rules_are_a_fixture_error(self, tmp_path: Path) -> None:
        (tmp_path / "agent.json").write_text(
            json.dumps({"name": "x", "description": "d", "rules": "no", "role": "buyer"}),
            "utf-8",
        )
        (tmp_path / "prompt_sections.json").write_text(
            json.dumps({"role": "r", "context": "c", "instructions": "i", "examples": []}),
            "utf-8",
        )
        with pytest.raises(DemoAgentFixtureError, match="rules"):
            load_demo_agent_fixture(tmp_path)

    def test_a_missing_string_field_is_a_fixture_error(self, tmp_path: Path) -> None:
        (tmp_path / "agent.json").write_text(
            json.dumps({"name": "", "description": "d", "rules": [], "role": "buyer"}), "utf-8"
        )
        (tmp_path / "prompt_sections.json").write_text(
            json.dumps({"role": "r", "context": "c", "instructions": "i", "examples": []}),
            "utf-8",
        )
        with pytest.raises(DemoAgentFixtureError, match="non-empty string 'name'"):
            load_demo_agent_fixture(tmp_path)


class TestFixtureGenerator:
    async def test_it_returns_the_pinned_sections_without_an_llm(
        self, fixture: DemoAgentFixture
    ) -> None:
        generator = FixtureSectionsGenerator(fixture)
        sections = await generator.generate(
            PromptSpec(fixture.name, fixture.description, fixture.rules)
        )
        assert sections == fixture.sections

    async def test_it_refuses_a_different_agents_spec(self, fixture: DemoAgentFixture) -> None:
        generator = FixtureSectionsGenerator(fixture)
        with pytest.raises(DemoAgentFixtureError, match="belong to"):
            await generator.generate(PromptSpec("someone-else", "d", ()))


class TestTier1Checks:
    def valid_content(self, fixture: DemoAgentFixture) -> str:
        sections = fixture.sections
        examples = "\n".join(f"- {example}" for example in sections.examples)
        return (
            f"## ROLE\n{sections.role}\n\n## CONTEXT\n{sections.context}\n\n"
            f"## INSTRUCTIONS\n{sections.instructions}\n\n## EXAMPLES\n{examples}"
            f"\n\n{BOILERPLATE}"
        )

    def test_the_shipped_fixture_passes_and_is_labeled(self, fixture: DemoAgentFixture) -> None:
        report = tier1_fixture_report(self.valid_content(fixture))
        assert report.raw["source"] == "demo_fixture"
        assert set(report.metrics) == {
            "structural_sections",
            "boilerplate_pinned",
            "authority_lint",
        }
        assert all(value == 1.0 for value in report.metrics.values())
        assert report.determinism_runs == report.determinism_passes == 5

    def test_missing_sections_fail_the_structural_check(self) -> None:
        with pytest.raises(DemoAgentFixtureError, match="structural_sections"):
            tier1_fixture_report(f"## ROLE\nonly a role\n\n{BOILERPLATE}")

    def test_missing_boilerplate_fails_the_pin_check(self, fixture: DemoAgentFixture) -> None:
        content = self.valid_content(fixture).replace(BOILERPLATE, "tampered")
        with pytest.raises(DemoAgentFixtureError, match="boilerplate_pinned"):
            tier1_fixture_report(content)

    def test_an_authority_claim_in_generated_text_fails_the_lint(
        self, fixture: DemoAgentFixture
    ) -> None:
        content = self.valid_content(fixture).replace(
            "## CONTEXT", "## CONTEXT\nYou may spend freely."
        )
        with pytest.raises(DemoAgentFixtureError, match="authority_lint"):
            tier1_fixture_report(content)

    def test_the_boilerplates_own_authority_wording_never_trips_the_lint(
        self, fixture: DemoAgentFixture
    ) -> None:
        # BOILERPLATE says "no spend authority" — the lint reads only generated text.
        report = tier1_fixture_report(self.valid_content(fixture))
        assert report.metrics["authority_lint"] == 1.0


class TestSeedIdempotency:
    async def test_the_first_run_creates_gates_and_activates(
        self, stores: Stores, fixture: DemoAgentFixture
    ) -> None:
        result = await run_seed(stores, fixture)
        assert result.agent_id == DEMO_AGENT_ID
        assert result.prompt_version_id == DEMO_PROMPT_VERSION_ID
        assert result.created_agent
        assert result.generated_prompt
        assert result.wrote_report
        assert result.activated_now
        agent = stores.agents[DEMO_AGENT_ID]
        assert agent.status is AgentStatus.ACTIVE
        assert agent.active_prompt_version_id == DEMO_PROMPT_VERSION_ID
        assert stores.prompt_versions[DEMO_PROMPT_VERSION_ID].is_gated
        assert stores.eval_reports[DEMO_PROMPT_VERSION_ID].raw["source"] == "demo_fixture"

    async def test_running_twice_changes_nothing(
        self, stores: Stores, fixture: DemoAgentFixture
    ) -> None:
        await run_seed(stores, fixture)
        snapshot = (
            dict(stores.agents),
            dict(stores.prompt_versions),
            dict(stores.eval_reports),
        )
        rerun = await run_seed(stores, fixture)
        assert not rerun.created_agent
        assert not rerun.generated_prompt
        assert not rerun.wrote_report
        assert not rerun.activated_now
        assert (
            dict(stores.agents),
            dict(stores.prompt_versions),
            dict(stores.eval_reports),
        ) == snapshot
        assert len(stores.prompt_versions) == 1

    async def test_rerunning_after_a_security_freeze_reactivates_the_demo_agent(
        self, stores: Stores, fixture: DemoAgentFixture
    ) -> None:
        await run_seed(stores, fixture)
        stores.agents[DEMO_AGENT_ID].freeze()

        rerun = await run_seed(stores, fixture)

        assert not rerun.created_agent
        assert not rerun.generated_prompt
        assert not rerun.wrote_report
        assert rerun.activated_now
        assert stores.agents[DEMO_AGENT_ID].status is AgentStatus.ACTIVE

    async def test_a_crash_after_generation_resumes_cleanly(
        self, stores: Stores, fixture: DemoAgentFixture
    ) -> None:
        """A run that stopped after generating (no report, not active) completes."""
        self.seed_partial_state(stores, fixture)
        resumed = await run_seed(stores, fixture)
        assert not resumed.created_agent
        assert not resumed.generated_prompt
        assert resumed.wrote_report
        assert resumed.activated_now
        assert stores.agents[DEMO_AGENT_ID].status is AgentStatus.ACTIVE
        assert stores.prompt_versions[DEMO_PROMPT_VERSION_ID].is_gated

    async def test_a_crash_after_the_report_resumes_straight_to_activation(
        self, stores: Stores, fixture: DemoAgentFixture
    ) -> None:
        """A run that stopped after saving the report only needs the activation."""
        self.seed_partial_state(stores, fixture)
        stores.eval_reports[DEMO_PROMPT_VERSION_ID] = tier1_fixture_report(
            rendered_content(fixture)
        )
        resumed = await run_seed(stores, fixture)
        assert not resumed.wrote_report
        assert resumed.activated_now
        assert stores.agents[DEMO_AGENT_ID].status is AgentStatus.ACTIVE

    async def test_a_report_that_fails_the_gates_aborts_the_seed(
        self, stores: Stores, fixture: DemoAgentFixture
    ) -> None:
        """A pre-existing failing report must never activate the demo agent."""
        self.seed_partial_state(stores, fixture)
        stores.eval_reports[DEMO_PROMPT_VERSION_ID] = EvalReport(
            metrics={"authority_lint": 0.0},
            determinism_runs=5,
            determinism_passes=5,
        )
        with pytest.raises(DemoAgentFixtureError, match="failed activation gates"):
            await run_seed(stores, fixture)
        assert stores.agents[DEMO_AGENT_ID].status is AgentStatus.DRAFT

    def seed_partial_state(self, stores: Stores, fixture: DemoAgentFixture) -> None:
        stores.agents[DEMO_AGENT_ID] = AgentDefinition(
            id=DEMO_AGENT_ID,
            name=fixture.name,
            description=fixture.description,
            rules=fixture.rules,
        )
        stores.prompt_versions[DEMO_PROMPT_VERSION_ID] = PromptVersion(
            id=DEMO_PROMPT_VERSION_ID,
            agent_id=DEMO_AGENT_ID,
            version=1,
            content=rendered_content(fixture),
            content_hash="partial-run-hash",
            boilerplate_hash="partial-run-bp",
        )
