"""compile_mandate node: verdict-to-state mapping."""

from procuregraph.infrastructure.graph.nodes.compile_mandate import make_compile_mandate
from tests.unit.application.conftest import demo_envelope
from tests.unit.infrastructure.graph.conftest import make_harness, mission_input


async def test_a_compiled_mandate_marks_the_state() -> None:
    harness = make_harness()
    node = make_compile_mandate(harness.container)
    update = await node(mission_input())
    assert update == {"mandate_compiled": True}


async def test_a_rejected_transcription_sets_the_typed_terminal() -> None:
    harness = make_harness(envelope=demo_envelope(quantity=0))
    node = make_compile_mandate(harness.container)
    update = await node(mission_input())
    assert update == {"mandate_compiled": False, "terminal_reason": "validation_reject"}
