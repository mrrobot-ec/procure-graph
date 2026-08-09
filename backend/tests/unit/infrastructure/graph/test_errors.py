"""Graph errors form a typed hierarchy with machine-readable context."""

import pytest

from procuregraph.infrastructure.graph.errors import (
    GraphRuntimeError,
    GraphVersionMismatchError,
    MissingStateError,
    MissionBusyError,
    StateSchemaMismatchError,
)


@pytest.mark.parametrize(
    "error",
    [
        GraphVersionMismatchError("a", "b"),
        StateSchemaMismatchError(1, 2),
        MissionBusyError("m-1"),
        MissingStateError("active_proposal_id"),
    ],
)
def test_every_graph_error_is_a_graph_runtime_error(error: GraphRuntimeError) -> None:
    assert isinstance(error, GraphRuntimeError)
    assert isinstance(error, RuntimeError)


def test_errors_carry_context() -> None:
    assert MissionBusyError("m-1").mission_id == "m-1"
    assert MissingStateError("k").key == "k"
    mismatch = GraphVersionMismatchError("old", "new")
    assert (mismatch.stored, mismatch.deployed) == ("old", "new")
    schema = StateSchemaMismatchError(1, 2)
    assert (schema.stored, schema.deployed) == (1, 2)
