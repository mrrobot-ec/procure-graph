"""Shared builders for agents-domain tests."""

from datetime import UTC, datetime
from uuid import UUID

from procuregraph.domain.agents.definition import AgentDefinition
from procuregraph.domain.agents.grant import SpendGrant
from procuregraph.domain.agents.prompt_version import PromptVersion
from procuregraph.domain.shared.ids import AgentId, GrantId, MissionId, PromptVersionId
from procuregraph.domain.shared.money import Money

AGENT = AgentId(UUID("00000000-0000-0000-0000-0000000000e1"))
OTHER_AGENT = AgentId(UUID("00000000-0000-0000-0000-0000000000e2"))
MISSION = MissionId(UUID("00000000-0000-0000-0000-0000000000b1"))
VERSION_ID = PromptVersionId(UUID(int=0x50))
GATE_INSTANT = datetime(2026, 8, 4, 12, 0, 0, tzinfo=UTC)


def make_agent(uid: AgentId = AGENT) -> AgentDefinition:
    return AgentDefinition(
        id=uid,
        name="ticket-buyer",
        description="buys ticket processing under mandate",
        rules=("never exceed the mandate",),
    )


def make_prompt(
    agent_id: AgentId = AGENT,
    version: int = 1,
    gated_at: datetime | None = None,
) -> PromptVersion:
    return PromptVersion(
        id=VERSION_ID,
        agent_id=agent_id,
        version=version,
        content="ROLE ...",
        content_hash="sha256:content",
        boilerplate_hash="sha256:boilerplate",
        gated_at=gated_at,
    )


def make_grant(
    uid: int = 0x60,
    mission_id: MissionId | None = MISSION,
    max_per_task_minor: int = 2000,
    max_total_minor: int | None = 2000,
) -> SpendGrant:
    return SpendGrant(
        id=GrantId(UUID(int=uid)),
        agent_id=AGENT,
        mission_id=mission_id,
        max_per_task=Money(max_per_task_minor, "USD"),
        granted_by="operator@example.com",
        max_total=Money(max_total_minor, "USD") if max_total_minor is not None else None,
    )
