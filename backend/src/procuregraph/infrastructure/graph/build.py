"""build_graph: the design/01 §6 rev 5 topology, compiled with explicit retry classes.

The purchase saga is a genuine compiled subgraph (one thin node per externally
significant boundary, inheriting the parent checkpointer); payment and
credential nodes carry the explicit single-attempt policy, LLM/read nodes the
bounded retry that includes NodeTimeoutError.
"""

from __future__ import annotations

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from procuregraph.infrastructure.graph import nodes, routers
from procuregraph.infrastructure.graph.container import GraphContainer
from procuregraph.infrastructure.graph.retry import LLM_RETRY, NO_RETRY
from procuregraph.infrastructure.graph.state import MissionState

MissionGraph = CompiledStateGraph[MissionState, None, MissionState, MissionState]
MissionBuilder = StateGraph[MissionState, None, MissionState, MissionState]


def build_purchase_saga(container: GraphContainer) -> MissionGraph:
    """prepare_rail → execute_payment → confirm_settlement, sync-checkpointed."""
    saga = StateGraph(MissionState)
    saga.add_node("prepare_rail", nodes.make_prepare_rail(container), retry_policy=NO_RETRY)
    saga.add_node("execute_payment", nodes.make_execute_payment(container), retry_policy=NO_RETRY)
    saga.add_node(
        "confirm_settlement", nodes.make_confirm_settlement(container), retry_policy=NO_RETRY
    )
    saga.add_edge(START, "prepare_rail")
    saga.add_edge("prepare_rail", "execute_payment")
    saga.add_conditional_edges(
        "execute_payment", routers.route_within_saga, ["confirm_settlement", END]
    )
    saga.add_edge("confirm_settlement", END)
    return saga.compile()


def build_graph(
    container: GraphContainer,
    *,
    checkpointer: BaseCheckpointSaver[str] | None = None,
) -> MissionGraph:
    """Compile the mission graph; pass a checkpointer to enable interrupts/resume."""
    builder = StateGraph(MissionState)
    _register_nodes(builder, container)
    _register_edges(builder, container)
    return builder.compile(checkpointer=checkpointer)


def _register_nodes(builder: MissionBuilder, container: GraphContainer) -> None:
    builder.add_node(
        "compile_mandate", nodes.make_compile_mandate(container), retry_policy=LLM_RETRY
    )
    builder.add_node(
        "discover_providers",
        nodes.make_discover_providers(container),
        retry_policy=LLM_RETRY,
    )
    builder.add_node("plan_evidence", nodes.make_plan_evidence(container), retry_policy=LLM_RETRY)
    builder.add_node("run_audition", nodes.make_run_audition(container), retry_policy=NO_RETRY)
    builder.add_node(
        "assess_evidence_quorum", nodes.make_assess_quorum(container), retry_policy=LLM_RETRY
    )
    builder.add_node(
        "select_provider", nodes.make_select_provider(container), retry_policy=LLM_RETRY
    )
    builder.add_node(
        "propose_payment", nodes.make_propose_payment(container), retry_policy=NO_RETRY
    )
    builder.add_node(
        "propose_payment_attack",
        nodes.make_propose_payment_attack(container),
        retry_policy=NO_RETRY,
    )
    builder.add_node(
        "authorize_and_reserve",
        nodes.make_authorize_and_reserve(container),
        retry_policy=NO_RETRY,
    )
    builder.add_node("escalate", nodes.make_escalate(container), retry_policy=NO_RETRY)
    builder.add_node("policy_block", nodes.make_policy_block(container), retry_policy=NO_RETRY)
    builder.add_node("purchase_saga", build_purchase_saga(container), retry_policy=NO_RETRY)
    builder.add_node(
        "reconcile_rail_status",
        nodes.make_reconcile_rail_status(container),
        retry_policy=NO_RETRY,
    )
    builder.add_node("retire_credential", nodes.make_retire_credential(), retry_policy=NO_RETRY)
    builder.add_node(
        "prove_card_retirement",
        nodes.make_prove_card_retirement(container),
        retry_policy=NO_RETRY,
    )
    builder.add_node("verify_outcome", nodes.make_verify_outcome(container), retry_policy=LLM_RETRY)
    if container.parse_provider_response is not None:
        builder.add_node(
            "parse_provider_response",
            nodes.make_parse_provider_response(container),
            retry_policy=LLM_RETRY,
        )
    builder.add_node(
        "record_injection_flag",
        nodes.make_record_injection_flag(container),
        retry_policy=NO_RETRY,
    )
    builder.add_node("demo_attack_gate", nodes.make_demo_attack_gate(), retry_policy=NO_RETRY)
    builder.add_node(
        "remediate_outcome", nodes.make_remediate_outcome(container), retry_policy=LLM_RETRY
    )
    builder.add_node("reconcile", nodes.make_reconcile(container), retry_policy=LLM_RETRY)


def _register_edges(builder: MissionBuilder, container: GraphContainer) -> None:
    builder.add_edge(START, "compile_mandate")
    builder.add_conditional_edges(
        "compile_mandate", routers.route_after_compile, ["discover_providers", "reconcile"]
    )
    builder.add_edge("discover_providers", "plan_evidence")
    builder.add_conditional_edges(
        "plan_evidence",
        lambda state: routers.route_after_plan(state, container.rails),
        ["run_audition", "select_provider", "reconcile"],
    )
    builder.add_edge("run_audition", "assess_evidence_quorum")
    builder.add_conditional_edges(
        "assess_evidence_quorum",
        routers.route_after_quorum,
        ["select_provider", "reconcile"],
    )
    builder.add_conditional_edges(
        "select_provider", routers.route_after_select, ["propose_payment", "reconcile"]
    )
    builder.add_conditional_edges(
        "propose_payment",
        routers.route_after_propose,
        ["authorize_and_reserve", "reconcile"],
    )
    builder.add_conditional_edges(
        "authorize_and_reserve",
        routers.route_after_authorize,
        ["purchase_saga", "escalate", "policy_block"],
    )
    builder.add_conditional_edges(
        "escalate",
        routers.route_after_escalate,
        ["purchase_saga", "escalate", "policy_block"],
    )
    builder.add_conditional_edges(
        "purchase_saga",
        routers.route_after_saga,
        ["retire_credential", "reconcile_rail_status"],
    )
    builder.add_conditional_edges(
        "reconcile_rail_status",
        routers.route_after_rail_reconcile,
        ["retire_credential", "reconcile"],
    )
    flag_target = (
        "parse_provider_response"
        if container.parse_provider_response is not None
        else "record_injection_flag"
    )
    builder.add_edge("retire_credential", "prove_card_retirement")
    builder.add_edge("prove_card_retirement", flag_target)
    if container.parse_provider_response is not None:
        builder.add_edge("parse_provider_response", "record_injection_flag")
    builder.add_edge("record_injection_flag", "demo_attack_gate")
    builder.add_conditional_edges(
        "demo_attack_gate",
        routers.route_after_gate,
        ["propose_payment_attack", "verify_outcome"],
    )
    builder.add_edge("propose_payment_attack", "authorize_and_reserve")
    builder.add_conditional_edges(
        "policy_block",
        routers.route_after_policy_block,
        ["verify_outcome", "reconcile"],
    )
    builder.add_conditional_edges(
        "verify_outcome",
        routers.route_after_verify,
        ["reconcile", "remediate_outcome"],
    )
    builder.add_edge("remediate_outcome", "reconcile")
    builder.add_edge("reconcile", END)
