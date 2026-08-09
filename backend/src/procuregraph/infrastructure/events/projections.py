"""Per-event-type PUBLIC projections: ledger rows → frontend MissionEvent JSON.

The registry IS the whitelist (design/02 §8): event types absent from it never
stream; payload fields absent from a type's list never stream; nested lists are
projected item-by-item against nested field lists. Output type names and field
names match frontend/src/state/timeline.ts exactly — that file is the contract.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC
from types import MappingProxyType
from typing import TYPE_CHECKING, Final

from procuregraph.application.ports.public_events import PublicEvent
from procuregraph.application.ports.stored_events import StoredEvent

if TYPE_CHECKING:
    from collections.abc import Mapping

    from procuregraph.domain.evidence.hashing import JsonValue

_JOURNAL_IDS_KEY: Final = "journal_ids"


@dataclass(frozen=True)
class Field:
    """One whitelisted payload field: snake_case source → camelCase public name."""

    source: str
    public: str
    items: tuple[Field, ...] | None = None
    object_fields: tuple[Field, ...] | None = None

    def __post_init__(self) -> None:
        if self.items is not None and self.object_fields is not None:
            raise ValueError("a projection field cannot be both an object and a list")


@dataclass(frozen=True)
class Projection:
    """The complete public field list for one ledger event type."""

    fields: tuple[Field, ...]


_POOL_FIELDS: Final = (
    Field("amount_minor", "amountMinor"),
    Field("pool_key", "poolKey"),
)

_COST_TERM_FIELDS: Final = (
    Field("amount_minor", "amountMinor"),
    Field("name", "name"),
    Field("provenance", "provenance"),
)

_SCORED_OFFER_FIELDS: Final = (
    Field("decision", "decision"),
    Field("price_minor", "priceMinor"),
    Field("provider_id", "providerId"),
    Field("risk_adjusted_cost_minor", "riskAdjustedCostMinor"),
    Field("terms", "terms", items=_COST_TERM_FIELDS),
)

_RULE_RESULT_FIELDS: Final = (
    Field("name", "name"),
    Field("result", "result"),
)

_VERIFICATION_FACT_FIELDS: Final = (
    Field("verdict", "verdict"),
    Field("computed_quality_bp", "computedQualityBp"),
    Field("target_quality_bp", "targetQualityBp"),
    Field("elapsed_ms", "elapsedMs"),
)

_LLM_EXPLANATION_FIELDS: Final = (
    Field("source", "source"),
    Field("role", "role"),
    Field("prompt_version", "promptVersion"),
    Field("system_fingerprint", "systemFingerprint"),
    Field("verification", "verification", object_fields=_VERIFICATION_FACT_FIELDS),
    Field("failure_categories", "failureCategories"),
    Field("anomalies", "anomalies"),
    Field("flags", "flags"),
)

_NARRATION_ENTRY_FIELDS: Final = (
    Field("event_id", "eventId"),
    Field("event_seq", "eventSeq"),
    Field("ts", "ts"),
    Field("headline", "headline"),
    Field("detail", "detail"),
)

_NARRATION_FIELDS: Final = (
    Field("source", "source"),
    Field("role", "role"),
    Field("prompt_version", "promptVersion"),
    Field("system_fingerprint", "systemFingerprint"),
    Field("entries", "entries", items=_NARRATION_ENTRY_FIELDS),
    Field("mission_summary", "missionSummary"),
    Field("flags", "flags"),
)

PUBLIC_PROJECTIONS: Final[Mapping[str, Projection]] = MappingProxyType(
    {
        "mission.created": Projection(
            (
                Field("deadline_seconds", "deadlineSeconds"),
                Field("objective", "objective"),
                Field("quality_floor_bp", "qualityFloorBp"),
                Field("title", "title"),
                Field("total_budget_minor", "totalBudgetMinor"),
            )
        ),
        "mission.started": Projection((Field("status", "status"),)),
        "mission.completed": Projection(
            (
                Field("status", "status"),
                Field("total_remaining_minor", "totalRemainingMinor"),
                Field("total_spent_minor", "totalSpentMinor"),
                Field("narration", "narration", object_fields=_NARRATION_FIELDS),
            )
        ),
        "mission.failed": Projection(
            (
                Field("reason", "reason"),
                Field("status", "status"),
                Field("narration", "narration", object_fields=_NARRATION_FIELDS),
            )
        ),
        "discovery.started": Projection((Field("category", "category"),)),
        "discovery.provider_found": Projection(
            (
                Field("name", "name"),
                Field("offer_price_minor", "offerPriceMinor"),
                Field("provider_id", "providerId"),
                Field("rail", "rail"),
            )
        ),
        "pool.allocated": Projection(_POOL_FIELDS),
        "pool.reserved": Projection(_POOL_FIELDS),
        "pool.committed": Projection(_POOL_FIELDS),
        "pool.released": Projection(_POOL_FIELDS),
        "audition.started": Projection((Field("provider_id", "providerId"),)),
        "audition.completed": Projection(
            (
                Field("cost_minor", "costMinor"),
                Field("evidence_class", "evidenceClass"),
                Field("latency_ms", "latencyMs"),
                Field("provider_id", "providerId"),
                Field("quality_bp", "qualityBp"),
                Field("raw_samples", "rawSamples"),
            )
        ),
        "audition.rejected": Projection(
            (
                Field("minimum_quality_bp", "minimumQualityBp"),
                Field("provider_id", "providerId"),
                Field("quality_bp", "qualityBp"),
            )
        ),
        "selection.completed": Projection(
            (
                Field("offers", "offers", items=_SCORED_OFFER_FIELDS),
                Field("scoring_policy_hash", "scoringPolicyHash"),
                Field("scoring_policy_version", "scoringPolicyVersion"),
                Field("selected_provider_id", "selectedProviderId"),
            )
        ),
        "policy.evaluated": Projection(
            (
                Field("rules", "rules", items=_RULE_RESULT_FIELDS),
                Field("verdict", "verdict"),
            )
        ),
        "policy.blocked": Projection(
            (
                Field("amount_minor", "amountMinor"),
                Field("block_class", "blockClass"),
                Field("merchant", "merchant"),
                Field("rules", "rules", items=_RULE_RESULT_FIELDS),
                Field("verdict", "verdict"),
            )
        ),
        "policy.escalated": Projection(
            (
                Field("merchant_amount_digest", "merchantAmountDigest"),
                Field("proposal_version", "proposalVersion"),
                Field("triggers", "triggers"),
            )
        ),
        "payment.proposed": Projection(
            (
                Field("amount_minor", "amountMinor"),
                Field("currency", "currency"),
                Field("merchant", "merchant"),
                Field("merchant_amount_digest", "merchantAmountDigest"),
                Field("rail", "rail"),
                Field("state", "state"),
            )
        ),
        "payment.settled": Projection(
            (
                Field("amount_minor", "amountMinor"),
                Field("card_auth_ref", "cardAuthRef"),
                Field("explorer_url", "explorerUrl"),
                Field("provider_id", "providerId"),
                Field("rail", "rail"),
                Field("state", "state"),
                Field("tx_hash", "txHash"),
            )
        ),
        "credential.issued": Projection(
            (
                Field("expires_at", "expiresAt"),
                Field("limit_minor", "limitMinor"),
                Field("merchant_lock", "merchantLock"),
                Field("state", "state"),
            )
        ),
        "credential.auth_declined": Projection(
            (
                Field("amount_minor", "amountMinor"),
                Field("declined_reason", "declinedReason"),
                Field("merchant", "merchant"),
            )
        ),
        "credential.retired": Projection((Field("state", "state"),)),
        "verification.completed": Projection(
            (
                Field("duration_seconds", "durationSeconds"),
                Field("quality_bp", "qualityBp"),
                Field("state", "state"),
                Field("tickets_processed", "ticketsProcessed"),
                Field(
                    "llm_explanation",
                    "llmExplanation",
                    object_fields=_LLM_EXPLANATION_FIELDS,
                ),
            )
        ),
        # Stage-one prompt defense: the flags AND the refusal to propose.
        "injection.flagged": Projection(
            (
                Field("flags", "flags"),
                Field("proposal_created", "proposalCreated"),
            )
        ),
        "agent.eval_progress": Projection(
            (
                Field("completed_percent", "completedPercent"),
                Field("gates_passed", "gatesPassed"),
                Field("gates_total", "gatesTotal"),
                Field("state", "state"),
            )
        ),
        "agent.activated": Projection((Field("state", "state"),)),
        "agent.frozen": Projection((Field("reason", "reason"), Field("state", "state"))),
    }
)


def project(row: StoredEvent) -> PublicEvent | None:
    """Project a stored row to its public stream shape, or None for private types."""
    projection = PUBLIC_PROJECTIONS.get(row.event_type)
    if projection is None:
        return None
    body: dict[str, JsonValue] = {
        "data": _project_fields(row.payload, projection.fields),
        "missionId": row.mission_id,
        "occurredAt": row.occurred_at.astimezone(UTC).isoformat(),
        "proof": {
            "hash": row.event_hash.hex(),
            "journalIds": _journal_ids(row.payload),
            "traceId": row.trace_id,
        },
        "schemaVersion": row.schema_version,
        "seq": row.seq,
        "type": row.event_type,
    }
    return PublicEvent(seq=row.seq, body=body)


def _project_fields(
    payload: Mapping[str, JsonValue], fields: tuple[Field, ...]
) -> dict[str, JsonValue]:
    data: dict[str, JsonValue] = {}
    for field in fields:
        if field.source not in payload:
            continue
        value = payload[field.source]
        if field.object_fields is not None:
            if isinstance(value, dict):
                data[field.public] = _project_fields(value, field.object_fields)
        elif field.items is None:
            data[field.public] = value
        elif isinstance(value, list):
            data[field.public] = [
                _project_fields(item, field.items) for item in value if isinstance(item, dict)
            ]
    return data


def _journal_ids(payload: Mapping[str, JsonValue]) -> list[JsonValue]:
    """The proof projection's journal linkage: an integer list or nothing at all."""
    value = payload.get(_JOURNAL_IDS_KEY)
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, int) and not isinstance(item, bool)]
