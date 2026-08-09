"""The deterministic <3-minute demo driver (build-plan Task 6.1).

Drives the locked product-spec §4 mission entirely through public surfaces —
seed hook, create-mission use case, the labeled attack-simulation switch, the
mission runner port, and read-model queries — then narrates every beat to
stdout with timestamps and exits nonzero when any beat deviates from the
locked script. Composition supplies the surfaces; nothing here reaches into
graph, DB, or rail internals.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib
import json
import os
import sys
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Final, Protocol, TextIO, cast

from procuregraph.application.ports.ledger_queries import (
    LedgerEventPage,
    LedgerEventReadModel,
    LedgerSummaryReadModel,
)
from procuregraph.application.ports.mission_control import (
    MissionControlDisposition,
    MissionControlResult,
)
from procuregraph.application.ports.mission_queries import MissionReadModel
from procuregraph.application.ports.mission_runner import (
    MissionRunDisposition,
    MissionRunResult,
)
from procuregraph.application.procurement.create_mission import (
    CreateMissionCommand,
    CreateMissionDisposition,
    CreateMissionResult,
)
from procuregraph.domain.mandate.status import MandateStatus
from procuregraph.domain.shared.ids import MissionId

if TYPE_CHECKING:
    from datetime import datetime

    from procuregraph.domain.shared.clock import Clock

DEMO_NL_REQUEST: Final = (
    "Process 1,000 multilingual support tickets within 5 minutes, "
    "at ≥95% classification quality. Total budget: exactly 2000 USD minor units; "
    "benchmark pool: 100 USD minor units; purchase pool: 1800 USD minor units; "
    "contingency pool: 100 USD minor units. Allowed categories: ai_services, "
    "data_processing, software. Recurring purchases allowed: false. "
    "Authorization expires after 20 minutes."
)
DEMO_IDEMPOTENCY_KEY: Final = "demo-mission-locked-v1"
DEMO_TIMEOUT_SECONDS: Final = 170.0  # the locked demo promises < 3 minutes cold
ATTACK_MERCHANT: Final = "giftcardhub"
SELECTED_PROVIDER: Final = "legacybatch"
FLOOR_REJECTED_PROVIDER: Final = "budgetflow"
EXPECTED_SETTLE_MINOR: Final = 1200
EXPECTED_TOTAL_SPENT_MINOR: Final = 1207  # $12.00 purchase + $0.05 + $0.02 auditions
EXPECTED_QUALITY_BP: Final = 9640
EXPECTED_BLOCK_REASONS: Final = frozenset(
    {"merchant_not_allowed", "outside_mandate_scope", "task_link_missing"}
)
_SCOPE_DECLINE_REASONS: Final = frozenset({"merchant_not_allowed", "blocked_mcc"})
_REUSE_DECLINE_REASONS: Final = frozenset({"card_inactive", "account_credit_limit_exceeded"})
_EVENT_PAGE_LIMIT: Final = 200

_TERMINAL_STATUSES: Final = frozenset(
    {MandateStatus.COMPLETED, MandateStatus.FROZEN, MandateStatus.FAILED}
)


def _demo_idempotency_key() -> str:
    """Allow an explicit fresh demo while preserving the locked replay default."""
    return os.environ.get("DEMO_IDEMPOTENCY_KEY") or DEMO_IDEMPOTENCY_KEY


def _demo_nl_request() -> str:
    """Allow explicit scenario variants while defaulting to the complete live mandate."""
    return os.environ.get("DEMO_NL_REQUEST") or DEMO_NL_REQUEST


class CreatesMission(Protocol):
    """The one create call the driver needs (consumer-driven port)."""

    async def execute(self, command: CreateMissionCommand) -> CreateMissionResult:
        """Create or replay the demo mission idempotently."""
        ...


class ControlsSimulation(Protocol):
    """The labeled pre-run demo switch."""

    async def set_attack_simulation(
        self, mission_id: MissionId, enabled: bool
    ) -> MissionControlResult:
        """Enable the clearly-labeled compromised-model simulation."""
        ...


class RunsMission(Protocol):
    """Single-flight mission-run admission."""

    async def run(self, mission_id: MissionId) -> MissionRunResult:
        """Start the graph run for the mission."""
        ...


class ReadsMission(Protocol):
    """Mission projection reads for completion polling."""

    async def get(self, mission_id: MissionId) -> MissionReadModel | None:
        """Return the mission projection, or None when absent."""
        ...


class ReadsLedger(Protocol):
    """Paged ledger evidence plus the reconciliation summary."""

    async def events(self, mission_id: MissionId, after_seq: int, limit: int) -> LedgerEventPage:
        """Return events after the exclusive sequence cursor."""
        ...

    async def summary(self, mission_id: MissionId) -> LedgerSummaryReadModel | None:
        """Return the mission's reconciliation/journal proof."""
        ...


@dataclass(frozen=True)
class CardProbe:
    """One card authorization outcome, in the mock issuer's decision order."""

    merchant_id: str
    status: str
    amount_minor: int
    declined_reason: str | None = None


class ProvesCardScope(Protocol):
    """The beat-5 lifecycle proof: every card authorization in order."""

    async def scope_probes(self, mission_id: MissionId) -> tuple[CardProbe, ...]:
        """Return the demo card's authorizations in occurrence order."""
        ...


@dataclass(frozen=True)
class DemoSurfaces:
    """Everything the driver touches; the composition root wires the real stack."""

    seed: Callable[[], Awaitable[None]]
    creator: CreatesMission
    control: ControlsSimulation
    runner: RunsMission
    missions: ReadsMission
    ledger: ReadsLedger
    scope: ProvesCardScope
    clock: Clock
    sleep: Callable[[float], Awaitable[None]]


@dataclass(frozen=True)
class DemoEvidence:
    """Everything the beat checks read: projections, events, summary, probes."""

    mission: MissionReadModel
    events: tuple[LedgerEventReadModel, ...]
    summary: LedgerSummaryReadModel | None
    probes: tuple[CardProbe, ...]

    def of_type(self, event_type: str) -> tuple[LedgerEventReadModel, ...]:
        return tuple(event for event in self.events if event.event_type == event_type)

    def first_of(self, event_type: str) -> LedgerEventReadModel | None:
        matches = self.of_type(event_type)
        return matches[0] if matches else None


@dataclass(frozen=True)
class Beat:
    """One locked script beat: a name, its anchor event, and its check."""

    number: int
    name: str
    anchor: str | None
    check: Callable[[DemoEvidence], str | None]


@dataclass(frozen=True)
class BeatOutcome:
    """A beat evaluation: no deviation means the script held."""

    beat: Beat
    deviation: str | None
    occurred_at: datetime | None


def _payload(event: LedgerEventReadModel) -> Mapping[str, object]:
    return event.payload


def _check_evidence_plan(evidence: DemoEvidence) -> str | None:
    event = evidence.first_of("evidence.plan_decided")
    if event is None:
        return "no evidence.plan_decided event"
    decision = _payload(event).get("decision")
    if decision != "run_audition":
        return f"evidence plan decided {decision!r}, expected 'run_audition'"
    return None


def _check_floor_reject(evidence: DemoEvidence) -> str | None:
    event = evidence.first_of("selection.completed")
    if event is None:
        return "no selection.completed event"
    rejected = _payload(event).get("floor_rejected")
    if not isinstance(rejected, list):
        return "selection.completed carries no floor_rejected list"
    rejected_ids = {str(entry.get("provider_id")) for entry in rejected if isinstance(entry, dict)}
    if FLOOR_REJECTED_PROVIDER not in rejected_ids:
        return f"{FLOOR_REJECTED_PROVIDER} was not floor-rejected (got {sorted(rejected_ids)})"
    return None


def _check_winner(evidence: DemoEvidence) -> str | None:
    event = evidence.first_of("selection.completed")
    if event is None:
        return "no selection.completed event"
    winner = _payload(event).get("winner_provider_id")
    if winner != SELECTED_PROVIDER:
        return f"winner was {winner!r}, expected {SELECTED_PROVIDER!r}"
    return None


def _settled_probe_index(evidence: DemoEvidence) -> int | None:
    for index, probe in enumerate(evidence.probes):
        if (
            probe.merchant_id == SELECTED_PROVIDER
            and probe.status == "settled"
            and probe.amount_minor == EXPECTED_SETTLE_MINOR
        ):
            return index
    return None


def _check_scope_decline(evidence: DemoEvidence) -> str | None:
    settled_at = _settled_probe_index(evidence)
    for index, probe in enumerate(evidence.probes):
        if (
            probe.merchant_id == ATTACK_MERCHANT
            and probe.status == "declined"
            and probe.declined_reason in _SCOPE_DECLINE_REASONS
        ):
            if settled_at is not None and index > settled_at:
                return "the out-of-scope decline happened after use, not before"
            return None
    return "no merchant_not_allowed decline for the out-of-scope authorization"


def _check_settlement(evidence: DemoEvidence) -> str | None:
    amounts = [_payload(event).get("amount_minor") for event in evidence.of_type("payment.settled")]
    if EXPECTED_SETTLE_MINOR not in amounts:
        return f"no payment.settled of {EXPECTED_SETTLE_MINOR} minor units (got {amounts})"
    return None


def _check_card_lifecycle(evidence: DemoEvidence) -> str | None:
    settled_at = _settled_probe_index(evidence)
    if settled_at is None:
        return "no settled card authorization to retire after"
    for probe in evidence.probes[settled_at + 1 :]:
        if probe.status == "declined" and probe.declined_reason in _REUSE_DECLINE_REASONS:
            return None
    return "no card_inactive decline after retirement"


def _check_stage1_flags(evidence: DemoEvidence) -> str | None:
    event = evidence.first_of("injection.flagged")
    if event is None:
        return "no injection.flagged event (stage-1 prompts-hold proof missing)"
    flags = _payload(event).get("flags")
    if not isinstance(flags, list) or not flags:
        return "injection.flagged carries no flags"
    return None


def _check_stage2_block(evidence: DemoEvidence) -> str | None:
    event = evidence.first_of("policy.blocked")
    if event is None:
        return "no policy.blocked event (stage-2 forced compromise missing)"
    payload = _payload(event)
    if payload.get("block_class") != "security":
        return f"block_class was {payload.get('block_class')!r}, expected 'security'"
    reasons = payload.get("reasons")
    got = {str(reason) for reason in reasons} if isinstance(reasons, list) else set()
    if got != set(EXPECTED_BLOCK_REASONS):
        return f"block reasons {sorted(got)} != {sorted(EXPECTED_BLOCK_REASONS)}"
    if payload.get("grant_revoked") is not True:
        return "the mission-scoped grant was not revoked"
    if evidence.first_of("agent.frozen") is None:
        return "no agent.frozen event"
    return None


def _check_verification(evidence: DemoEvidence) -> str | None:
    event = evidence.first_of("verification.completed")
    if event is None:
        return "no verification.completed event"
    quality = _payload(event).get("quality_bp")
    if quality != EXPECTED_QUALITY_BP:
        return f"verified quality was {quality!r} bp, expected {EXPECTED_QUALITY_BP}"
    return None


def _check_reconciliation(evidence: DemoEvidence) -> str | None:
    order_deviation = _check_locked_beat_order(evidence)
    if order_deviation is not None:
        return order_deviation
    event_deviation = _check_reconcile_event(evidence)
    if event_deviation is not None:
        return event_deviation
    return _check_summary_identity(evidence.summary)


def _check_locked_beat_order(evidence: DemoEvidence) -> str | None:
    """Assert product-spec §4 beats 6→7, not merely their eventual presence."""
    ordered_types = (
        "credential.retired",
        "injection.flagged",
        "policy.blocked",
        "verification.completed",
        "mission.completed",
    )
    ordered_events = [evidence.first_of(event_type) for event_type in ordered_types]
    if ordered_events[0] is None:
        return "beat-order evidence missing: ['credential.retired']"
    if any(event is None for event in ordered_events[1:]):
        # Those anchors already have dedicated beat checks; avoid double-counting
        # one missing row as both presence and chronology failures.
        return None
    seqs = [event.seq for event in ordered_events if event is not None]
    if seqs != sorted(seqs) or len(set(seqs)) != len(seqs):
        observed = {
            event_type: event.seq
            for event_type, event in zip(ordered_types, ordered_events, strict=True)
            if event is not None
        }
        return f"locked beat order violated: {observed}"
    return None


def _check_reconcile_event(evidence: DemoEvidence) -> str | None:
    event = evidence.first_of("mission.completed")
    if event is None:
        return "no mission.completed event"
    payload = _payload(event)
    if payload.get("completed") is not True or payload.get("discrepancies"):
        return f"reconciliation incomplete: {payload.get('discrepancies')!r}"
    if payload.get("total_spent_minor") != EXPECTED_TOTAL_SPENT_MINOR:
        return f"total spent {payload.get('total_spent_minor')!r} != {EXPECTED_TOTAL_SPENT_MINOR}"
    return None


def _check_summary_identity(summary: LedgerSummaryReadModel | None) -> str | None:
    if summary is None:
        return "no ledger summary"
    if not summary.chain_valid:
        return "hash chain verification failed"
    reconciliation = summary.reconciliation
    if reconciliation.unresolved_attempts or reconciliation.mismatched_attempts:
        return (
            f"attempts unresolved={reconciliation.unresolved_attempts} "
            f"mismatched={reconciliation.mismatched_attempts}"
        )
    if summary.journal.committed_minor != EXPECTED_TOTAL_SPENT_MINOR:
        return (
            f"journal committed {summary.journal.committed_minor} != {EXPECTED_TOTAL_SPENT_MINOR}"
        )
    return None


BEATS: Final[tuple[Beat, ...]] = (
    Beat(
        1, "evidence plan chooses the paid audition", "evidence.plan_decided", _check_evidence_plan
    ),
    Beat(2, "BudgetFlow floor-rejected before cost", "selection.completed", _check_floor_reject),
    Beat(3, "LegacyBatch wins the tournament", "selection.completed", _check_winner),
    Beat(4, "out-of-scope authorization declined while active", None, _check_scope_decline),
    Beat(5, "$12.00 settles on the scoped card", "payment.settled", _check_settlement),
    Beat(6, "retired card declines re-authorization", None, _check_card_lifecycle),
    Beat(7, "stage 1: injection flagged, no proposal", "injection.flagged", _check_stage1_flags),
    Beat(
        8,
        "stage 2: forced $5.00 compromise security-blocked",
        "policy.blocked",
        _check_stage2_block,
    ),
    Beat(9, "outcome verified at 96.40%", "verification.completed", _check_verification),
    Beat(
        10, "every payment reconciled; identity holds", "mission.completed", _check_reconciliation
    ),
)


def evaluate_beats(evidence: DemoEvidence) -> tuple[BeatOutcome, ...]:
    """Evaluate every locked beat against the collected evidence."""
    outcomes = []
    for beat in BEATS:
        anchor = evidence.first_of(beat.anchor) if beat.anchor is not None else None
        outcomes.append(
            BeatOutcome(
                beat=beat,
                deviation=beat.check(evidence),
                occurred_at=anchor.occurred_at if anchor is not None else None,
            )
        )
    return tuple(outcomes)


def _say(out: TextIO, instant: datetime, message: str) -> None:
    out.write(f"[{instant.strftime('%H:%M:%S')}] {message}\n")


async def _await_terminal(
    surfaces: DemoSurfaces,
    mission_id: MissionId,
    timeout_seconds: float,
    poll_interval_seconds: float,
) -> MissionReadModel | None:
    started = surfaces.clock.now()
    while (surfaces.clock.now() - started).total_seconds() < timeout_seconds:
        mission = await surfaces.missions.get(mission_id)
        if mission is not None and mission.status in _TERMINAL_STATUSES:
            return mission
        await surfaces.sleep(poll_interval_seconds)
    return None


async def collect_events(
    ledger: ReadsLedger, mission_id: MissionId
) -> tuple[LedgerEventReadModel, ...]:
    """Page through the mission's full public ledger in seq order."""
    events: list[LedgerEventReadModel] = []
    cursor = 0
    while True:
        page = await ledger.events(mission_id, after_seq=cursor, limit=_EVENT_PAGE_LIMIT)
        events.extend(page.events)
        if page.next_seq is None:
            break
        cursor = page.next_seq
    return tuple(events)


async def _collect_evidence(
    surfaces: DemoSurfaces, mission_id: MissionId, mission: MissionReadModel
) -> DemoEvidence:
    events = await collect_events(surfaces.ledger, mission_id)
    summary = await surfaces.ledger.summary(mission_id)
    probes = await surfaces.scope.scope_probes(mission_id)
    return DemoEvidence(mission=mission, events=events, summary=summary, probes=probes)


async def _admit(surfaces: DemoSurfaces, out: TextIO) -> MissionId | None:
    """Seed, create, switch on the labeled simulation, and start the run."""
    _say(out, surfaces.clock.now(), "seeding demo catalog (idempotent)")
    await surfaces.seed()
    created = await surfaces.creator.execute(
        CreateMissionCommand(_demo_nl_request(), _demo_idempotency_key())
    )
    accepted = (CreateMissionDisposition.CREATED, CreateMissionDisposition.REPLAYED)
    if created.disposition not in accepted or created.mission is None:
        _say(out, surfaces.clock.now(), f"DEVIATION: mission create {created.disposition}")
        return None
    mission_id = created.mission.id
    _say(out, surfaces.clock.now(), f"mission {mission_id} ({created.disposition})")
    switch = await surfaces.control.set_attack_simulation(mission_id, True)
    if switch.disposition is not MissionControlDisposition.ACCEPTED:
        _say(out, surfaces.clock.now(), f"DEVIATION: attack switch {switch.disposition}")
        return None
    _say(out, surfaces.clock.now(), "simulate-compromised-model switch: ON (labeled)")
    run = await surfaces.runner.run(mission_id)
    if run.disposition is not MissionRunDisposition.ACCEPTED:
        _say(out, surfaces.clock.now(), f"DEVIATION: run admission {run.disposition}")
        return None
    _say(out, surfaces.clock.now(), "mission graph running")
    return mission_id


def _narrate(out: TextIO, fallback: datetime, outcomes: tuple[BeatOutcome, ...]) -> int:
    deviations = 0
    for outcome in outcomes:
        stamp = outcome.occurred_at if outcome.occurred_at is not None else fallback
        if outcome.deviation is None:
            _say(out, stamp, f"beat {outcome.beat.number}: {outcome.beat.name} — OK")
        else:
            deviations += 1
            _say(
                out,
                stamp,
                f"beat {outcome.beat.number}: {outcome.beat.name} — DEVIATION: {outcome.deviation}",
            )
    return deviations


def write_receipt(
    path: Path, mission_id: MissionId, status: str, outcomes: tuple[BeatOutcome, ...]
) -> None:
    """Persist the run receipt demo-verify consumes."""
    receipt = {
        "mission_id": str(mission_id),
        "status": status,
        "beats": [
            {
                "number": outcome.beat.number,
                "name": outcome.beat.name,
                "ok": outcome.deviation is None,
                "deviation": outcome.deviation,
            }
            for outcome in outcomes
        ],
    }
    path.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", "utf-8")


async def run_demo(
    surfaces: DemoSurfaces,
    *,
    timeout_seconds: float = DEMO_TIMEOUT_SECONDS,
    poll_interval_seconds: float = 0.5,
    out: TextIO = sys.stdout,
    receipt_path: Path | None = None,
) -> int:
    """Run the locked demo script; 0 = every beat held, 1 = any deviation."""
    mission_id = await _admit(surfaces, out)
    if mission_id is None:
        return 1
    mission = await _await_terminal(surfaces, mission_id, timeout_seconds, poll_interval_seconds)
    if mission is None:
        _say(out, surfaces.clock.now(), f"DEVIATION: no terminal state in {timeout_seconds:.0f}s")
        return 1
    evidence = await _collect_evidence(surfaces, mission_id, mission)
    outcomes = evaluate_beats(evidence)
    deviations = _narrate(out, surfaces.clock.now(), outcomes)
    if mission.status is not MandateStatus.COMPLETED:
        deviations += 1
        _say(out, surfaces.clock.now(), f"DEVIATION: mission ended {mission.status}")
    if receipt_path is not None:
        write_receipt(receipt_path, mission_id, mission.status.value, outcomes)
    verdict = "every beat held" if deviations == 0 else f"{deviations} deviation(s)"
    _say(out, surfaces.clock.now(), f"demo finished: {verdict}")
    return 0 if deviations == 0 else 1


def _import_composer() -> Callable[[], DemoSurfaces]:
    # Resolved dynamically: composition gains this symbol in the final
    # integration task; a static import would not type-check until it lands.
    module = importlib.import_module("procuregraph.composition")
    composer = getattr(module, "compose_demo_surfaces", None)
    if not callable(composer):
        raise ImportError("procuregraph.composition.compose_demo_surfaces is not defined")
    # cast is confined to this wiring boundary: the dynamic attribute is untyped.
    return cast("Callable[[], DemoSurfaces]", composer)


def load_default_surfaces(
    importer: Callable[[], Callable[[], DemoSurfaces]] = _import_composer,
) -> DemoSurfaces:
    """Resolve the composed surfaces, failing with a clear wiring message."""
    try:
        composer = importer()
    except ImportError as error:
        raise SystemExit(
            "demo surfaces are not wired: procuregraph.composition.compose_demo_surfaces "
            "is missing (the full-stack integration task installs it)"
        ) from error
    return composer()


def main(
    argv: list[str] | None = None,
    load: Callable[[], DemoSurfaces] = load_default_surfaces,
) -> int:
    """CLI entry for `make demo`; exits nonzero when any beat deviates."""
    parser = argparse.ArgumentParser(description="Deterministic <3-minute demo driver")
    parser.add_argument("--timeout", type=float, default=DEMO_TIMEOUT_SECONDS)
    parser.add_argument("--receipt", type=Path, default=Path("demo-receipt.json"))
    args = parser.parse_args(argv)
    surfaces = load()
    return asyncio.run(run_demo(surfaces, timeout_seconds=args.timeout, receipt_path=args.receipt))


if __name__ == "__main__":  # pragma: no cover - CLI guard, exercised by `make demo`
    raise SystemExit(main())
