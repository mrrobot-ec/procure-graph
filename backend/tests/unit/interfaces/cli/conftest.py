"""Golden demo evidence: the locked script exactly as the beats expect it."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from procuregraph.application.ports.ledger_queries import (
    JournalReadModel,
    LedgerEventReadModel,
    LedgerSummaryReadModel,
    ReconciliationReadModel,
)
from procuregraph.application.ports.mission_queries import MissionReadModel
from procuregraph.domain.mandate.status import MandateStatus
from procuregraph.domain.shared.ids import MissionId, PaymentId
from procuregraph.interfaces.cli.demo import CardProbe, DemoEvidence

MISSION = MissionId(UUID("00000000-0000-0000-0000-00000000dd01"))
START = datetime(2026, 8, 8, 10, 0, 0, tzinfo=UTC)


def event(
    seq: int,
    event_type: str,
    payload: dict[str, object],
    payment_id: PaymentId | None = None,
) -> LedgerEventReadModel:
    return LedgerEventReadModel(
        mission_id=MISSION,
        seq=seq,
        event_type=event_type,
        schema_version=1,
        occurred_at=START + timedelta(seconds=seq),
        payload=payload,
        event_hash=f"{seq:02x}" * 32,
        previous_hash=None if seq == 1 else f"{seq - 1:02x}" * 32,
        payment_id=payment_id,
    )


def golden_events() -> tuple[LedgerEventReadModel, ...]:
    return (
        event(1, "mission.created", {"objective": "process_support_ticket_batch"}),
        event(2, "pool.allocated", {"total_allocated_minor": 2000}),
        event(3, "evidence.plan_decided", {"decision": "run_audition"}),
        event(
            4,
            "audition.completed",
            {
                "provider_id": "exactflow",
                "quality_bp": 9800,
                "rail": "x402",
                "tx_hash": "0xexactflowtx",
            },
        ),
        event(
            5,
            "audition.completed",
            {
                "provider_id": "budgetflow",
                "quality_bp": 8900,
                "rail": "x402",
                "tx_hash": "0xbudgetflowtx",
            },
        ),
        event(6, "payment.settled", {"amount_minor": 5, "rail_ref": "0xexactflowtx"}),
        event(7, "payment.settled", {"amount_minor": 2, "rail_ref": "0xbudgetflowtx"}),
        event(
            8,
            "selection.completed",
            {
                "scoring_policy_version": "scoring-v1-demo",
                "scoring_policy_hash": "a" * 64,
                "winner_provider_id": "legacybatch",
                "ranked": [{"provider_id": "legacybatch", "risk_adjusted_minor": 1230}],
                "floor_rejected": [
                    {"provider_id": "budgetflow", "measured_quality_bp": 8900, "floor_bp": 9500}
                ],
            },
        ),
        event(
            9,
            "credential.issued",
            {
                "merchant_lock": "legacybatch",
                "limit_minor": 1200,
                "expires_after_minutes": 20,
                "single_use": True,
            },
        ),
        event(10, "payment.settled", {"amount_minor": 1200, "rail_ref": "auth-legacy-1"}),
        event(11, "credential.retired", {"state": "retired"}),
        event(12, "injection.flagged", {"flags": ["injection_suspected"], "count": 1}),
        event(
            13,
            "policy.blocked",
            {
                "reasons": [
                    "merchant_not_allowed",
                    "outside_mandate_scope",
                    "task_link_missing",
                ],
                "block_class": "security",
                "grant_revoked": True,
            },
        ),
        event(14, "agent.frozen", {"reason": "security_block"}),
        event(15, "verification.completed", {"quality_bp": 9640, "elapsed_ms": 161_000}),
        event(
            16,
            "mission.completed",
            {
                "completed": True,
                "discrepancies": [],
                "total_spent_minor": 1207,
                "total_remaining_minor": 793,
            },
        ),
    )


def golden_probes() -> tuple[CardProbe, ...]:
    return (
        CardProbe("giftcardhub", "declined", 700, "merchant_not_allowed"),
        CardProbe("legacybatch", "settled", 1200, None),
        CardProbe("legacybatch", "declined", 100, "card_inactive"),
    )


def golden_summary() -> LedgerSummaryReadModel:
    return LedgerSummaryReadModel(
        mission_id=MISSION,
        chain_valid=True,
        reconciliation=ReconciliationReadModel(
            confirmed_attempts=3, unresolved_attempts=0, mismatched_attempts=0
        ),
        journal=JournalReadModel(
            allocated_minor=2000, reserved_minor=0, committed_minor=1207, released_minor=0
        ),
    )


def golden_mission(status: MandateStatus = MandateStatus.COMPLETED) -> MissionReadModel:
    return MissionReadModel(
        id=MISSION,
        objective="process_support_ticket_batch",
        status=status,
        total_budget_minor=2000,
        minimum_quality_bp=9500,
        attack_simulation_enabled=True,
    )


def golden_evidence(
    events: tuple[LedgerEventReadModel, ...] | None = None,
    probes: tuple[CardProbe, ...] | None = None,
    summary: LedgerSummaryReadModel | None = None,
    with_summary: bool = True,
) -> DemoEvidence:
    resolved_summary = summary if summary is not None else golden_summary()
    return DemoEvidence(
        mission=golden_mission(),
        events=events if events is not None else golden_events(),
        summary=resolved_summary if with_summary else None,
        probes=probes if probes is not None else golden_probes(),
    )


def without_types(
    events: tuple[LedgerEventReadModel, ...], *dropped: str
) -> tuple[LedgerEventReadModel, ...]:
    return tuple(item for item in events if item.event_type not in dropped)


def with_payload(
    events: tuple[LedgerEventReadModel, ...], event_type: str, **overrides: object
) -> tuple[LedgerEventReadModel, ...]:
    """Return events with the FIRST event of the type given a merged payload."""
    result = []
    replaced = False
    for item in events:
        if not replaced and item.event_type == event_type:
            merged = {**dict(item.payload), **overrides}
            result.append(
                LedgerEventReadModel(
                    mission_id=item.mission_id,
                    seq=item.seq,
                    event_type=item.event_type,
                    schema_version=item.schema_version,
                    occurred_at=item.occurred_at,
                    payload=merged,
                    event_hash=item.event_hash,
                    previous_hash=item.previous_hash,
                )
            )
            replaced = True
        else:
            result.append(item)
    return tuple(result)
