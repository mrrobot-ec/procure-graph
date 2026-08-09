"""MissionState reducers, packet parsing, and stamped initial state."""

from uuid import UUID

from procuregraph.infrastructure.graph.state import (
    AuditionPacket,
    MissionState,
    append_unique,
    initial_mission_state,
    merge_ids,
    mission_uuid,
)
from procuregraph.infrastructure.graph.versions import GRAPH_VERSION, STATE_SCHEMA_VERSION
from tests.unit.infrastructure.graph.conftest import GRAPH_MISSION


class TestReducers:
    def test_merge_ids_merges_provider_keyed_ids(self) -> None:
        assert merge_ids({"a": "1"}, {"b": "2"}) == {"a": "1", "b": "2"}
        assert merge_ids(None, None) == {}

    def test_append_unique_never_duplicates_a_subgraph_write_back(self) -> None:
        assert append_unique(["p1"], ["p1"]) == ["p1"]
        assert append_unique(["p1"], ["p2"]) == ["p1", "p2"]
        assert append_unique(None, ["p1"]) == ["p1"]
        assert append_unique(["p1"], None) == ["p1"]


def test_checkpoint_schema_rejects_every_non_id_non_routing_flag_key() -> None:
    id_keys = {
        "mission_id",
        "reused_evidence_source_mission_id",
        "reused_audition_ids_by_provider",
        "audition_offer_ids",
        "audition_ids_by_provider",
        "failed_audition_provider_ids",
        "verification_id",
        "selected_offer_id",
        "purchase_task_id",
        "proposal_ids",
        "active_proposal_id",
        "active_attempt_id",
        "provider_response_artifact_id",
        "settled_proposal_id",
    }
    routing_flag_keys = {
        "schema_version",
        "graph_version",
        "mandate_compiled",
        "evidence_plan_decision",
        "quorum_proceed",
        "authorize_decision",
        "escalation_decision",
        "saga_outcome",
        "rail_reconciliation",
        "credential_retired",
        "retirement_proven",
        "verification_passed",
        "injection_flags",
        "attack_simulation",
        "attack_executed",
        "terminal_reason",
    }

    assert set(MissionState.__annotations__) == id_keys | routing_flag_keys


class TestInitialState:
    def test_the_input_state_is_version_stamped(self) -> None:
        state = initial_mission_state(GRAPH_MISSION)
        assert state["graph_version"] == GRAPH_VERSION
        assert state["schema_version"] == STATE_SCHEMA_VERSION
        assert state["mission_id"] == GRAPH_MISSION
        assert state["attack_simulation"] is False
        assert state["attack_executed"] is False
        assert state["proposal_ids"] == []
        assert state["terminal_reason"] is None

    def test_attack_and_flags_inputs_are_carried(self) -> None:
        state = initial_mission_state(
            GRAPH_MISSION, attack_simulation=True, injection_flags=("f1",)
        )
        assert state["attack_simulation"] is True
        assert state["injection_flags"] == ["f1"]

    def test_mission_uuid_parses_state_and_packets(self) -> None:
        state = initial_mission_state(GRAPH_MISSION)
        packet = AuditionPacket(
            mission_id=GRAPH_MISSION,
            audition_offer_id=str(UUID(int=1)),
        )
        assert mission_uuid(state) == UUID(GRAPH_MISSION)
        assert mission_uuid(packet) == UUID(GRAPH_MISSION)
