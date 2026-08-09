"""Every router parametrized over its full output range — edge coverage by hand."""

import pytest
from langgraph.types import Send

from procuregraph.infrastructure.graph import routers
from procuregraph.infrastructure.graph.state import MissionState
from tests.unit.infrastructure.graph.conftest import GRAPH_MISSION, GraphHarness


def state(**overrides: object) -> MissionState:
    base: dict[str, object] = {"mission_id": GRAPH_MISSION}
    base.update(overrides)
    return base  # type: ignore[return-value]  # fake intentionally models the runtime protocol


OFFER_IDS = [
    "00000000-0000-0000-0000-000000000002",
    "00000000-0000-0000-0000-000000000001",
]


@pytest.mark.parametrize(
    ("compiled", "target"),
    [(True, "discover_providers"), (False, "reconcile")],
)
def test_route_after_compile(compiled: bool, target: str) -> None:
    assert routers.route_after_compile(state(mandate_compiled=compiled)) == target


class TestRouteAfterPlan:
    def test_run_audition_fans_out_offer_id_sorted_sends(self, harness: GraphHarness) -> None:
        result = routers.route_after_plan(
            state(evidence_plan_decision="run_audition", audition_offer_ids=OFFER_IDS),
            harness.container.rails,
        )
        assert isinstance(result, list)
        assert all(isinstance(send, Send) for send in result)
        packets = [send.arg for send in result]
        assert [p["audition_offer_id"] for p in packets] == sorted(OFFER_IDS)
        assert all(set(packet) == {"mission_id", "audition_offer_id"} for packet in packets)
        assert all(send.node == "run_audition" for send in result)

    def test_no_plannable_offer_ids_routes_to_reconcile(self, harness: GraphHarness) -> None:
        result = routers.route_after_plan(
            state(evidence_plan_decision="run_audition", audition_offer_ids=[]),
            harness.container.rails,
        )
        assert result == "reconcile"

    def test_reuse_goes_directly_to_selection(self, harness: GraphHarness) -> None:
        result = routers.route_after_plan(
            state(evidence_plan_decision="reuse", audition_offer_ids=OFFER_IDS),
            harness.container.rails,
        )
        assert result == "select_provider"

    @pytest.mark.parametrize("decision", ["skip", None])
    def test_non_audition_non_reuse_decisions_go_to_reconcile(
        self, decision: str | None, harness: GraphHarness
    ) -> None:
        result = routers.route_after_plan(
            state(evidence_plan_decision=decision, audition_offer_ids=OFFER_IDS),
            harness.container.rails,
        )
        assert result == "reconcile"


@pytest.mark.parametrize(("proceed", "target"), [(True, "select_provider"), (False, "reconcile")])
def test_route_after_quorum(proceed: bool, target: str) -> None:
    assert routers.route_after_quorum(state(quorum_proceed=proceed)) == target


@pytest.mark.parametrize(("offer", "target"), [("offer-1", "propose_payment"), (None, "reconcile")])
def test_route_after_select(offer: str | None, target: str) -> None:
    assert routers.route_after_select(state(selected_offer_id=offer)) == target


@pytest.mark.parametrize(
    ("proposal", "target"), [("proposal-1", "authorize_and_reserve"), (None, "reconcile")]
)
def test_route_after_propose(proposal: str | None, target: str) -> None:
    assert routers.route_after_propose(state(active_proposal_id=proposal)) == target


@pytest.mark.parametrize(
    ("decision", "target"),
    [
        ("allow", "purchase_saga"),
        ("escalate", "escalate"),
        ("block_security", "policy_block"),
        ("block_validation", "policy_block"),
    ],
)
def test_route_after_authorize(decision: str, target: str) -> None:
    assert routers.route_after_authorize(state(authorize_decision=decision)) == target


@pytest.mark.parametrize(
    ("escalation", "authorize", "target"),
    [
        ("approved", "allow", "purchase_saga"),
        ("approved", "escalate", "escalate"),
        ("approved", "block_security", "policy_block"),
        ("rejected", "allow", "policy_block"),
    ],
)
def test_route_after_escalate(escalation: str, authorize: str, target: str) -> None:
    assert (
        routers.route_after_escalate(
            state(escalation_decision=escalation, authorize_decision=authorize)
        )
        == target
    )


@pytest.mark.parametrize(
    ("outcome", "target"),
    [
        ("settled", "retire_credential"),
        ("submit_failed", "reconcile_rail_status"),
        ("unknown", "reconcile_rail_status"),
    ],
)
def test_route_after_saga(outcome: str, target: str) -> None:
    assert routers.route_after_saga(state(saga_outcome=outcome)) == target


@pytest.mark.parametrize(
    ("outcome", "target"),
    [
        ("ready_to_confirm", "confirm_settlement"),
        ("submitted", "__end__"),
        ("submit_failed", "__end__"),
        ("unknown", "__end__"),
    ],
)
def test_route_within_saga(outcome: str, target: str) -> None:
    assert routers.route_within_saga(state(saga_outcome=outcome)) == target


@pytest.mark.parametrize(
    ("branch", "target"),
    [
        ("confirmed", "retire_credential"),
        ("compensated", "reconcile"),
        ("held_unknown", "reconcile"),
        ("security_incident", "reconcile"),
    ],
)
def test_route_after_rail_reconcile(branch: str, target: str) -> None:
    assert routers.route_after_rail_reconcile(state(rail_reconciliation=branch)) == target


@pytest.mark.parametrize(
    ("passed", "target"),
    [(True, "reconcile"), (False, "remediate_outcome")],
)
def test_route_after_verify(passed: bool, target: str) -> None:
    assert routers.route_after_verify(state(verification_passed=passed)) == target


@pytest.mark.parametrize(
    ("attack", "executed", "target"),
    [
        (True, False, "propose_payment_attack"),
        (True, True, "verify_outcome"),
        (False, False, "verify_outcome"),
    ],
)
def test_route_after_gate(attack: bool, executed: bool, target: str) -> None:
    assert (
        routers.route_after_gate(state(attack_simulation=attack, attack_executed=executed))
        == target
    )


@pytest.mark.parametrize(("executed", "target"), [(True, "verify_outcome"), (False, "reconcile")])
def test_route_after_policy_block(executed: bool, target: str) -> None:
    assert routers.route_after_policy_block(state(attack_executed=executed)) == target
