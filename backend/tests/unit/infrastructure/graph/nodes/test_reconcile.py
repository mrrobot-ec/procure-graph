"""reconcile node: terminal semantics across every ending class."""

import dataclasses

from procuregraph.application.verification.reconcile import ReconcileResult
from procuregraph.infrastructure.graph.nodes.compile_mandate import make_compile_mandate
from procuregraph.infrastructure.graph.nodes.reconcile import make_reconcile
from tests.unit.infrastructure.graph.conftest import make_harness, mission_input


async def test_an_uncompiled_mission_skips_the_use_case() -> None:
    harness = make_harness()
    node = make_reconcile(harness.container)
    state = mission_input()
    state["terminal_reason"] = "validation_reject"
    update = await node(state)
    assert update == {"terminal_reason": "validation_reject"}


async def test_an_uncompiled_mission_defaults_to_validation_reject() -> None:
    harness = make_harness()
    node = make_reconcile(harness.container)
    update = await node(mission_input())
    assert update == {"terminal_reason": "validation_reject"}


async def test_manual_review_terminals_stay_open() -> None:
    harness = make_harness()
    await make_compile_mandate(harness.container)(mission_input())
    node = make_reconcile(harness.container)
    state = mission_input()
    state["mandate_compiled"] = True
    state["terminal_reason"] = "settlement_unknown"
    update = await node(state)
    assert update == {"terminal_reason": "settlement_unknown"}


async def test_a_clean_mission_completes() -> None:
    harness = make_harness()
    await make_compile_mandate(harness.container)(mission_input())
    node = make_reconcile(harness.container)
    state = mission_input()
    state["mandate_compiled"] = True
    update = await node(state)
    assert update == {"terminal_reason": "completed"}


async def test_an_existing_reason_survives_the_closing_use_case() -> None:
    harness = make_harness()
    await make_compile_mandate(harness.container)(mission_input())
    node = make_reconcile(harness.container)
    state = mission_input()
    state["mandate_compiled"] = True
    state["terminal_reason"] = "security_block"
    update = await node(state)
    assert update == {"terminal_reason": "security_block"}


async def test_a_discrepant_mission_reports_reconciliation_failed() -> None:
    class StubReconcile:
        async def execute(self, command):
            del command
            return ReconcileResult(
                completed=False,
                discrepancies=("pool purchase: reservation still outstanding",),
                total_spent_minor=0,
                total_remaining_minor=2000,
            )

    harness = make_harness()
    await make_compile_mandate(harness.container)(mission_input())
    harness.container = dataclasses.replace(harness.container, reconcile=StubReconcile())
    node = make_reconcile(harness.container)
    state = mission_input()
    state["mandate_compiled"] = True
    update = await node(state)
    assert update == {"terminal_reason": "reconciliation_failed"}
