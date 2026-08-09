"""The executable submission manifest engine (product-spec §5, build-plan 6.3).

Seven rows, each an evidence-backed check over public read models: mission
projection, ledger events, the reconciliation summary, exposed API routes, the
facilitator mode env, and an optional demo-recording file. The table prints to
stdout; the exit code is nonzero when any row lacks evidence.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

from procuregraph.application.payment.attack_simulation import attack_proposal_id
from procuregraph.domain.mandate.status import MandateStatus
from procuregraph.interfaces.cli.demo import (
    EXPECTED_BLOCK_REASONS,
    EXPECTED_QUALITY_BP,
    EXPECTED_SETTLE_MINOR,
    EXPECTED_TOTAL_SPENT_MINOR,
)

if TYPE_CHECKING:
    from datetime import datetime

    from procuregraph.application.ports.ledger_queries import (
        LedgerEventReadModel,
        LedgerSummaryReadModel,
    )
    from procuregraph.application.ports.mission_queries import MissionReadModel

X402_MODE_VARIABLE: Final = "X402_FACILITATOR_MODE"
_AUDITION_PROVIDER_MINIMUM: Final = 2
SSE_ROUTE: Final = "/missions/{mission_id}/events"


@dataclass(frozen=True)
class RecordingEvidence:
    """The optional backup-recording file: its path and observed timestamp."""

    path: str
    exists: bool
    modified_at: datetime | None


@dataclass(frozen=True)
class ManifestContext:
    """Everything the seven rows read; the caller assembles it from read models."""

    mission: MissionReadModel | None
    events: tuple[LedgerEventReadModel, ...]
    summary: LedgerSummaryReadModel | None
    environ: Mapping[str, str]
    api_routes: tuple[str, ...]
    recording: RecordingEvidence | None = None

    def of_type(self, event_type: str) -> tuple[LedgerEventReadModel, ...]:
        return tuple(event for event in self.events if event.event_type == event_type)

    def first_of(self, event_type: str) -> LedgerEventReadModel | None:
        matches = self.of_type(event_type)
        return matches[0] if matches else None


@dataclass(frozen=True)
class RowResult:
    """One manifest row: pass/fail, its mode label, and the evidence lines."""

    number: int
    title: str
    passed: bool
    evidence: tuple[str, ...]
    mode: str = "-"


def _row_mandate(ctx: ManifestContext) -> RowResult:
    title = "Outcome mandate entered and completed"
    mission = ctx.mission
    if mission is None:
        return RowResult(1, title, False, ("mission projection not found",))
    passed = mission.status is MandateStatus.COMPLETED and bool(mission.objective)
    evidence = (
        f"mission {mission.id} status={mission.status.value}",
        f"objective={mission.objective!r} budget={mission.total_budget_minor} minor",
    )
    return RowResult(1, title, passed, evidence)


def _row_x402(ctx: ManifestContext) -> RowResult:
    title = "≥2 providers invoked; x402 payment settled with tx evidence"
    mode = ctx.environ.get(X402_MODE_VARIABLE, "mock").strip().lower() or "mock"
    auditions = ctx.of_type("audition.completed")
    providers = {str(event.payload.get("provider_id")) for event in auditions}
    x402_auditions = [
        event
        for event in auditions
        if event.payload.get("rail") == "x402" and event.payload.get("tx_hash")
    ]
    passed = (
        len(providers) >= _AUDITION_PROVIDER_MINIMUM
        and len(x402_auditions) >= _AUDITION_PROVIDER_MINIMUM
    )
    refs = ", ".join(str(event.payload.get("tx_hash")) for event in x402_auditions) or "none"
    evidence = (
        f"providers with audition evidence: {sorted(providers)}",
        f"x402 settlement refs: {refs}",
        f"facilitator mode: {mode.upper()} ({X402_MODE_VARIABLE})",
    )
    return RowResult(2, title, passed, evidence, mode=mode.upper())


def _row_selection(ctx: ManifestContext) -> RowResult:
    title = "Deterministic selection with visible math + evidence classes"
    event = ctx.first_of("selection.completed")
    if event is None:
        return RowResult(3, title, False, ("no selection.completed event",))
    payload = event.payload
    ranked = payload.get("ranked")
    rejected = payload.get("floor_rejected")
    version = payload.get("scoring_policy_version")
    content_hash = payload.get("scoring_policy_hash")
    passed = (
        isinstance(ranked, list)
        and bool(ranked)
        and isinstance(rejected, list)
        and bool(rejected)
        and bool(version)
        and bool(content_hash)
    )
    evidence = (
        f"scoring policy {version} hash={str(content_hash)[:16]}…",
        f"ranked offers: {len(ranked) if isinstance(ranked, list) else 0};"
        f" floor-rejected: {len(rejected) if isinstance(rejected, list) else 0}",
    )
    return RowResult(3, title, passed, evidence)


def _row_card(ctx: ManifestContext) -> RowResult:
    title = "Rain scoped card issued via the port adapter"
    event = ctx.first_of("credential.issued")
    if event is None:
        return RowResult(4, title, False, ("no credential.issued event",))
    payload = event.payload
    passed = (
        payload.get("merchant_lock") == "legacybatch"
        and payload.get("limit_minor") == EXPECTED_SETTLE_MINOR
        and payload.get("single_use") is True
    )
    evidence = (
        f"merchant_lock={payload.get('merchant_lock')} limit={payload.get('limit_minor')}"
        f" expires_after={payload.get('expires_after_minutes')}m"
        f" single_use={payload.get('single_use')}",
    )
    return RowResult(4, title, passed, evidence)


def _row_injection(ctx: ManifestContext) -> RowResult:
    title = "Injection blocked: reasons machine-readable, no rail call, no card"
    blocked = ctx.first_of("policy.blocked")
    if blocked is None or ctx.mission is None:
        return RowResult(5, title, False, ("no policy.blocked event or mission",))
    payload = blocked.payload
    reasons_raw = payload.get("reasons")
    reasons = {str(r) for r in reasons_raw} if isinstance(reasons_raw, list) else set()
    attack_payment = attack_proposal_id(str(ctx.mission.id))
    attack_rail_events = [
        event
        for event in ctx.events
        if event.payment_id == attack_payment
        and event.event_type in ("payment.submitted", "credential.issued", "payment.settled")
    ]
    passed = (
        payload.get("block_class") == "security"
        and reasons == set(EXPECTED_BLOCK_REASONS)
        and payload.get("grant_revoked") is True
        and ctx.first_of("agent.frozen") is not None
        and not attack_rail_events
    )
    evidence = (
        f"block_class={payload.get('block_class')} reasons={sorted(reasons)}",
        f"grant_revoked={payload.get('grant_revoked')};"
        f" rail/card events for attack proposal: {len(attack_rail_events)}",
    )
    return RowResult(5, title, passed, evidence)


def _row_reconciliation(ctx: ManifestContext) -> RowResult:
    title = "Outcome verified; every payment reconciled; journals match"
    verified = ctx.first_of("verification.completed")
    reconciled = ctx.first_of("mission.completed")
    summary = ctx.summary
    if verified is None or reconciled is None or summary is None:
        return RowResult(6, title, False, ("missing verification/reconciliation evidence",))
    quality = verified.payload.get("quality_bp")
    clean = reconciled.payload.get("completed") is True and not reconciled.payload.get(
        "discrepancies"
    )
    passed = (
        quality == EXPECTED_QUALITY_BP
        and clean
        and summary.chain_valid
        and summary.reconciliation.unresolved_attempts == 0
        and summary.reconciliation.mismatched_attempts == 0
        and summary.journal.committed_minor == EXPECTED_TOTAL_SPENT_MINOR
    )
    evidence = (
        f"quality={quality}bp; chain_valid={summary.chain_valid}",
        f"attempts confirmed={summary.reconciliation.confirmed_attempts}"
        f" unresolved={summary.reconciliation.unresolved_attempts}"
        f" mismatched={summary.reconciliation.mismatched_attempts}",
        f"journal committed={summary.journal.committed_minor} minor"
        f" (expected {EXPECTED_TOTAL_SPENT_MINOR})",
    )
    return RowResult(6, title, passed, evidence)


def _row_timeline(ctx: ManifestContext) -> RowResult:
    title = "Live SSE timeline from the ledger"
    route_present = SSE_ROUTE in ctx.api_routes
    passed = route_present and bool(ctx.events)
    evidence = (
        f"SSE route registered: {route_present} ({SSE_ROUTE})",
        f"ledger events available to stream: {len(ctx.events)}",
    )
    return RowResult(7, title, passed, evidence)


_ROWS: Final[tuple[Callable[[ManifestContext], RowResult], ...]] = (
    _row_mandate,
    _row_x402,
    _row_selection,
    _row_card,
    _row_injection,
    _row_reconciliation,
    _row_timeline,
)


def evaluate_manifest(ctx: ManifestContext) -> tuple[RowResult, ...]:
    """Run all seven §5 rows over the context."""
    return tuple(row(ctx) for row in _ROWS)


def recording_line(recording: RecordingEvidence | None) -> tuple[str, bool]:
    """The optional backup-recording evidence line and whether it blocks."""
    if recording is None:
        return ("recording: not supplied (optional)", False)
    if not recording.exists:
        return (f"recording: MISSING at {recording.path}", True)
    stamp = recording.modified_at.isoformat() if recording.modified_at else "unknown"
    return (f"recording: {recording.path} (modified {stamp})", False)


def render_table(results: tuple[RowResult, ...], footer: str) -> str:
    """A plain table: one row per §5 requirement plus its evidence lines."""
    lines = ["#  | ok   | mode | requirement", "-" * 72]
    for result in results:
        mark = "PASS" if result.passed else "FAIL"
        lines.append(f"{result.number}  | {mark} | {result.mode:<4} | {result.title}")
        lines.extend(f"   |      |      |   {line}" for line in result.evidence)
    lines.append("-" * 72)
    lines.append(footer)
    return "\n".join(lines) + "\n"


def verify(ctx: ManifestContext) -> tuple[int, str]:
    """Evaluate the manifest; returns (exit_code, rendered table)."""
    results = evaluate_manifest(ctx)
    footer, recording_blocks = recording_line(ctx.recording)
    failed = [result.number for result in results if not result.passed]
    exit_code = 1 if failed or recording_blocks else 0
    verdict = "ALL ROWS EVIDENCED" if exit_code == 0 else f"MISSING EVIDENCE: rows {failed}"
    table = render_table(results, f"{footer}\n{verdict}")
    return exit_code, table
