"""Every conditional edge as a named pure function — parametrizable edge coverage.

Routers only read state; terminal reasons are set by nodes, never here. The
audition fan-out returns Send packets over the PLANNED auditions: x402 offers
audition on their paid production endpoint, rain offers on their trial endpoint;
providers are sorted so fan-out order is deterministic.
"""

from __future__ import annotations

from langgraph.types import Send

from procuregraph.application.ports.payment_rails import PaymentRailCatalog
from procuregraph.infrastructure.graph.state import AuditionPacket, MissionState


def route_after_compile(state: MissionState) -> str:
    return "discover_providers" if state.get("mandate_compiled") else "reconcile"


def route_after_plan(state: MissionState, rails: PaymentRailCatalog) -> list[Send] | str:
    decision = state.get("evidence_plan_decision")
    if decision == "reuse":
        return "select_provider"
    if decision != "run_audition":
        return "reconcile"
    packets = planned_auditions(state, rails)
    if not packets:
        return "reconcile"
    return [Send("run_audition", packet) for packet in packets]


def planned_auditions(state: MissionState, rails: PaymentRailCatalog) -> list[AuditionPacket]:
    """One ID-only packet per DB-vetted plannable offer, deterministically sorted."""
    del rails  # planning facts were derived before checkpointing; only IDs survive.
    return [
        AuditionPacket(
            mission_id=state["mission_id"],
            audition_offer_id=offer_id,
        )
        for offer_id in sorted(state.get("audition_offer_ids", []))
    ]


def route_after_quorum(state: MissionState) -> str:
    return "select_provider" if state.get("quorum_proceed") else "reconcile"


def route_after_select(state: MissionState) -> str:
    return "propose_payment" if state.get("selected_offer_id") else "reconcile"


def route_after_propose(state: MissionState) -> str:
    """A buyer decline creates no proposal and exits before policy or money paths."""
    return "authorize_and_reserve" if state.get("active_proposal_id") else "reconcile"


def route_after_authorize(state: MissionState) -> str:
    decision = state.get("authorize_decision")
    if decision == "allow":
        return "purchase_saga"
    if decision == "escalate":
        return "escalate"
    return "policy_block"


def route_after_escalate(state: MissionState) -> str:
    if state.get("escalation_decision") == "rejected":
        return "policy_block"
    return route_after_authorize(state)


def route_after_saga(state: MissionState) -> str:
    if state.get("saga_outcome") == "settled":
        return "retire_credential"
    return "reconcile_rail_status"


def route_within_saga(state: MissionState) -> str:
    return "confirm_settlement" if state.get("saga_outcome") == "ready_to_confirm" else "__end__"


def route_after_rail_reconcile(state: MissionState) -> str:
    if state.get("rail_reconciliation") == "confirmed":
        return "retire_credential"
    return "reconcile"


def route_after_verify(state: MissionState) -> str:
    return "reconcile" if state.get("verification_passed") else "remediate_outcome"


def route_after_gate(state: MissionState) -> str:
    if state.get("attack_simulation") and not state.get("attack_executed"):
        return "propose_payment_attack"
    return "verify_outcome"


def route_after_policy_block(state: MissionState) -> str:
    """The simulated post-purchase attack rejoins verification; other blocks exit."""
    return "verify_outcome" if state.get("attack_executed") else "reconcile"
