"""CI drift gate: ledger producers ≡ public projections ≡ the frontend union.

Wave-3 finding 1 shipped a registry whose 26 dotted keys had an EMPTY
intersection with the 23 snake_case types the application actually wrote, and
finding 2 explains why it stayed green: the old test hard-coded the frontend
union as a Python literal and never read `timeline.ts`. Both sides are derived
here — producers by walking the application AST, the union by parsing the
TypeScript — so neither can drift without failing.

The canonical vocabulary is DOTTED at `events.type` (coordinator ruling,
2026-08-04). Private types are declared, not inferred: the registry IS the
public whitelist (design/02 §8), so an event may be deliberately unstreamed,
but never accidentally.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from procuregraph.infrastructure.events.projections import PUBLIC_PROJECTIONS

_BACKEND_ROOT = Path(__file__).resolve().parents[4]
_REPOSITORY_ROOT = _BACKEND_ROOT.parent
_APPLICATION_ROOT = _BACKEND_ROOT / "src" / "procuregraph" / "application"
_TIMELINE_TS = _REPOSITORY_ROOT / "frontend" / "src" / "state" / "timeline.ts"

_LEDGER_EVENT_TS = re.compile(r"LedgerEvent<\s*'([^']+)'")

# Types written to the ledger that deliberately never stream. Every entry is a
# reviewed decision: internal saga bookkeeping, security evidence, or a row whose
# payload carries operator-only detail. Adding one is a whitelist decision.
PRIVATE_EVENT_TYPES = frozenset(
    {
        "audition.failed",  # provider/rail execution failure; UI shows the rejection
        "discovery.money_normalized",  # LLM observation versus trusted catalog, operator-only
        "evidence.plan_decided",  # planner rationale, operator-facing
        "outcome.remediated",  # remediation bookkeeping
        "payment.authorized",  # carries pool_id and approver identity
        "payment.compensated",  # carries attempt ids and release detail
        "payment.settlement_unknown",  # ambiguous rail state, operator-facing
        "payment.submit_failed",  # rail submit detail
        "payment.submitted",  # pre-settlement, superseded by payment.settled
        "quorum.assessed",  # evidence-count bookkeeping
        "rail.issuance_unknown",  # ambiguous issuance, operator-facing
        "security.incident",  # deliberately never public (design/04 Layer 5)
        "selection.failed",  # no winner; mission.failed carries the public terminal
        "verification.failed",  # mission.failed carries the public terminal
    }
)


def _string_constant(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _module_constants(tree: ast.Module) -> dict[str, str]:
    """Module-level `NAME = "literal"` bindings, so `event_type=NAME` resolves."""
    constants: dict[str, str] = {}
    for statement in tree.body:
        if not isinstance(statement, ast.Assign):
            continue
        value = _string_constant(statement.value)
        if value is None:
            continue
        for target in statement.targets:
            if isinstance(target, ast.Name):
                constants[target.id] = value
    return constants


def _emitted_strings(node: ast.AST, constants: dict[str, str]) -> list[str]:
    """Resolve one `event_type=`/`event=` argument to every literal it can be."""
    literal = _string_constant(node)
    if literal is not None:
        return [literal]
    if isinstance(node, ast.Name):
        resolved = constants.get(node.id)
        return [resolved] if resolved is not None else []
    if isinstance(node, ast.IfExp):
        return _emitted_strings(node.body, constants) + _emitted_strings(node.orelse, constants)
    return []


def ledger_event_types() -> frozenset[str]:
    """Every `events.type` the application layer can write, read from the AST."""
    produced: set[str] = set()
    for module in sorted(_APPLICATION_ROOT.rglob("*.py")):
        tree = ast.parse(module.read_text(encoding="utf-8"), filename=str(module))
        constants = _module_constants(tree)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            for keyword in node.keywords:
                if keyword.arg in {"event_type", "event"}:
                    produced.update(_emitted_strings(keyword.value, constants))
    return frozenset(produced)


def frontend_union_types() -> frozenset[str]:
    """The `MissionEvent` union, parsed out of the TypeScript contract itself."""
    return frozenset(_LEDGER_EVENT_TS.findall(_TIMELINE_TS.read_text(encoding="utf-8")))


def test_the_frontend_contract_is_actually_readable() -> None:
    # A parse that silently returns nothing would make every assertion below vacuous.
    assert _TIMELINE_TS.is_file()
    assert len(frontend_union_types()) > 20


def test_producers_are_actually_discoverable() -> None:
    # Same positive control for the AST side.
    produced = ledger_event_types()
    assert "payment.settled" in produced
    assert len(produced) > 20


def test_the_registry_covers_exactly_the_frontend_union() -> None:
    assert set(PUBLIC_PROJECTIONS) == set(frontend_union_types())


def test_every_public_projection_has_a_real_producer() -> None:
    unproduced = set(PUBLIC_PROJECTIONS) - ledger_event_types()
    assert unproduced == set(), f"projected but never written: {sorted(unproduced)}"


def test_every_producer_is_public_or_declared_private() -> None:
    undeclared = ledger_event_types() - set(PUBLIC_PROJECTIONS) - PRIVATE_EVENT_TYPES
    assert undeclared == set(), f"written but neither projected nor declared: {sorted(undeclared)}"


def test_no_private_declaration_is_stale() -> None:
    stale = PRIVATE_EVENT_TYPES - ledger_event_types()
    assert stale == set(), f"declared private but never written: {sorted(stale)}"


@pytest.mark.parametrize("event_type", sorted(ledger_event_types()))
def test_every_ledger_type_uses_the_dotted_vocabulary(event_type: str) -> None:
    assert "." in event_type, f"{event_type!r} is not dotted"
    assert event_type == event_type.lower()
