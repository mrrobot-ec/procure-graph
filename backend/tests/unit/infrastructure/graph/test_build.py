"""Topology lock: the edge set of the compiled graph is asserted explicitly."""

import dataclasses

from langgraph.graph import END, START

from procuregraph.application.verification.parse_provider_response import ParseProviderResponse
from procuregraph.infrastructure.graph.build import build_graph, build_purchase_saga
from tests.unit.infrastructure.graph.conftest import GraphHarness


class FlagsOnlyParser:
    async def parse(self, context) -> tuple[str, ...]:
        del context
        return ()


EXPECTED_EDGES = {
    (START, "compile_mandate"),
    ("compile_mandate", "discover_providers"),
    ("compile_mandate", "reconcile"),
    ("discover_providers", "plan_evidence"),
    ("plan_evidence", "run_audition"),
    ("plan_evidence", "select_provider"),
    ("plan_evidence", "reconcile"),
    ("run_audition", "assess_evidence_quorum"),
    ("assess_evidence_quorum", "select_provider"),
    ("assess_evidence_quorum", "reconcile"),
    ("select_provider", "propose_payment"),
    ("select_provider", "reconcile"),
    ("propose_payment", "authorize_and_reserve"),
    ("propose_payment", "reconcile"),
    ("authorize_and_reserve", "purchase_saga"),
    ("authorize_and_reserve", "escalate"),
    ("authorize_and_reserve", "policy_block"),
    ("escalate", "purchase_saga"),
    ("escalate", "escalate"),
    ("escalate", "policy_block"),
    ("purchase_saga", "retire_credential"),
    ("purchase_saga", "reconcile_rail_status"),
    ("reconcile_rail_status", "retire_credential"),
    ("reconcile_rail_status", "reconcile"),
    ("retire_credential", "prove_card_retirement"),
    ("prove_card_retirement", "record_injection_flag"),
    ("verify_outcome", "reconcile"),
    ("verify_outcome", "remediate_outcome"),
    ("record_injection_flag", "demo_attack_gate"),
    ("demo_attack_gate", "propose_payment_attack"),
    ("demo_attack_gate", "verify_outcome"),
    ("propose_payment_attack", "authorize_and_reserve"),
    ("remediate_outcome", "reconcile"),
    ("policy_block", "reconcile"),
    ("policy_block", "verify_outcome"),
    ("reconcile", END),
}

EXPECTED_SAGA_EDGES = {
    (START, "prepare_rail"),
    ("prepare_rail", "execute_payment"),
    ("execute_payment", "confirm_settlement"),
    ("execute_payment", END),
    ("confirm_settlement", END),
}


def test_the_mission_topology_is_locked(harness: GraphHarness) -> None:
    graph = harness.graph()
    edges = {(edge.source, edge.target) for edge in graph.get_graph().edges}
    assert edges == EXPECTED_EDGES


def test_the_purchase_saga_topology_is_locked(harness: GraphHarness) -> None:
    saga = build_purchase_saga(harness.container)
    edges = {(edge.source, edge.target) for edge in saga.get_graph().edges}
    assert edges == EXPECTED_SAGA_EDGES


def test_live_buyer_topology_inserts_parse_before_the_unchanged_ledger_node(
    harness: GraphHarness,
) -> None:
    live = dataclasses.replace(
        harness.container,
        parse_provider_response=ParseProviderResponse(
            harness.container.compile_mandate.uow,
            FlagsOnlyParser(),
        ),
    )

    edges = {(edge.source, edge.target) for edge in build_graph(live).get_graph().edges}

    expected = EXPECTED_EDGES - {("prove_card_retirement", "record_injection_flag")}
    expected |= {
        ("prove_card_retirement", "parse_provider_response"),
        ("parse_provider_response", "record_injection_flag"),
    }
    assert edges == expected


def test_every_topology_node_exists(harness: GraphHarness) -> None:
    graph = harness.graph()
    nodes = set(graph.get_graph().nodes)
    assert {
        "compile_mandate",
        "discover_providers",
        "plan_evidence",
        "run_audition",
        "assess_evidence_quorum",
        "select_provider",
        "propose_payment",
        "propose_payment_attack",
        "authorize_and_reserve",
        "escalate",
        "policy_block",
        "purchase_saga",
        "reconcile_rail_status",
        "retire_credential",
        "prove_card_retirement",
        "verify_outcome",
        "record_injection_flag",
        "demo_attack_gate",
        "remediate_outcome",
        "reconcile",
    } <= nodes
