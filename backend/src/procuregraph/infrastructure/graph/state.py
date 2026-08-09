"""MissionState: IDs only, keyed dicts for parallel results, versioned (design/01 §6).

The ledger is never mirrored here; receipts, prompts, events, and secrets stay in
the database behind use cases. Parallel Send branches write provider-keyed dicts
through merge reducers because branch ordering is not guaranteed.
"""

from __future__ import annotations

from collections.abc import Awaitable
from typing import Annotated, Protocol, TypedDict
from uuid import UUID

from procuregraph.infrastructure.graph.versions import GRAPH_VERSION, STATE_SCHEMA_VERSION

type NodeUpdate = dict[str, object]


class NodeFn(Protocol):
    """A mission node: named `state` parameter so it satisfies langgraph's protocol."""

    def __call__(self, state: MissionState) -> Awaitable[NodeUpdate]: ...


class AuditionNodeFn(Protocol):
    """A Send-target node receiving the audition packet instead of full state."""

    def __call__(self, state: AuditionPacket) -> Awaitable[NodeUpdate]: ...


def append_unique(current: list[str] | None, update: list[str] | None) -> list[str]:
    """Reducer: append new ids in arrival order; a shared-state subgraph writing
    the inherited list back must not duplicate it."""
    merged = list(current or [])
    for item in update or []:
        if item not in merged:
            merged.append(item)
    return merged


def merge_ids(current: dict[str, str] | None, update: dict[str, str] | None) -> dict[str, str]:
    """Reducer: merge provider-keyed id maps from parallel branches."""
    merged = dict(current or {})
    merged.update(update or {})
    return merged


class MissionState(TypedDict, total=False):
    schema_version: int
    graph_version: str
    mission_id: str
    mandate_compiled: bool
    evidence_plan_decision: str | None
    reused_evidence_source_mission_id: str | None
    reused_audition_ids_by_provider: dict[str, str]
    audition_offer_ids: Annotated[list[str], append_unique]
    audition_ids_by_provider: Annotated[dict[str, str], merge_ids]
    failed_audition_provider_ids: Annotated[list[str], append_unique]
    verification_id: str | None
    quorum_proceed: bool | None
    selected_offer_id: str | None
    purchase_task_id: str | None
    proposal_ids: Annotated[list[str], append_unique]
    active_proposal_id: str | None
    active_attempt_id: str | None
    provider_response_artifact_id: str | None
    settled_proposal_id: str | None
    authorize_decision: str | None
    escalation_decision: str | None
    saga_outcome: str | None
    rail_reconciliation: str | None
    credential_retired: bool
    retirement_proven: bool
    verification_passed: bool | None
    injection_flags: list[str]
    attack_simulation: bool
    attack_executed: bool
    terminal_reason: str | None


class AuditionPacket(TypedDict):
    """The Send payload one audition branch receives (design/01 correction 1)."""

    mission_id: str
    audition_offer_id: str


def mission_uuid(state: MissionState | AuditionPacket) -> UUID:
    """Parse the thread's mission id (thread_id = mission_id, bare UUID)."""
    return UUID(state["mission_id"])


def initial_mission_state(
    mission_id: str,
    *,
    attack_simulation: bool = False,
    injection_flags: tuple[str, ...] = (),
) -> MissionState:
    """The stamped input state for a fresh mission thread (thread_id = mission_id)."""
    return MissionState(
        schema_version=STATE_SCHEMA_VERSION,
        graph_version=GRAPH_VERSION,
        mission_id=mission_id,
        attack_simulation=attack_simulation,
        attack_executed=False,
        injection_flags=list(injection_flags),
        proposal_ids=[],
        terminal_reason=None,
    )
