"""Version pins: resume across graph or schema versions fails loudly."""

import pytest

from procuregraph.infrastructure.graph.errors import (
    GraphVersionMismatchError,
    StateSchemaMismatchError,
)
from procuregraph.infrastructure.graph.versions import (
    GRAPH_VERSION,
    STATE_SCHEMA_VERSION,
    ensure_version_compatible,
)


def test_the_deployed_versions_pass() -> None:
    ensure_version_compatible(
        {"graph_version": GRAPH_VERSION, "schema_version": STATE_SCHEMA_VERSION}
    )


def test_a_foreign_graph_version_fails_loudly() -> None:
    with pytest.raises(GraphVersionMismatchError) as exc:
        ensure_version_compatible(
            {"graph_version": "mission-graph/0", "schema_version": STATE_SCHEMA_VERSION}
        )
    assert exc.value.stored == "mission-graph/0"
    assert exc.value.deployed == GRAPH_VERSION


def test_a_missing_version_fails_loudly() -> None:
    with pytest.raises(GraphVersionMismatchError):
        ensure_version_compatible({})


def test_a_foreign_schema_version_fails_loudly() -> None:
    with pytest.raises(StateSchemaMismatchError) as exc:
        ensure_version_compatible(
            {"graph_version": GRAPH_VERSION, "schema_version": STATE_SCHEMA_VERSION + 1}
        )
    assert exc.value.stored == STATE_SCHEMA_VERSION + 1
