"""Graph and state-schema version pins; resume across versions fails loudly."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from procuregraph.infrastructure.graph.errors import (
    GraphVersionMismatchError,
    StateSchemaMismatchError,
)

GRAPH_VERSION: Final = "mission-graph/2"
STATE_SCHEMA_VERSION: Final = 1


def ensure_version_compatible(state: Mapping[str, object]) -> None:
    """Refuse to resume a checkpoint stamped by a different graph or schema."""
    stored_graph = str(state.get("graph_version", ""))
    if stored_graph != GRAPH_VERSION:
        raise GraphVersionMismatchError(stored=stored_graph, deployed=GRAPH_VERSION)
    stored_schema = int(str(state.get("schema_version", 0)))
    if stored_schema != STATE_SCHEMA_VERSION:
        raise StateSchemaMismatchError(stored=stored_schema, deployed=STATE_SCHEMA_VERSION)
