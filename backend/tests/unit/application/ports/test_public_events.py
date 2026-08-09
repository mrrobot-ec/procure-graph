"""Projection whitelist: only registered types and listed fields ever stream."""

import json

import pytest

from procuregraph.infrastructure.events.projections import (
    Field,
    project,
)
from tests.unit.infrastructure.events.conftest import MISSION, stored_event

CANARY = "internal_card_number"
CANARY_VALUE = "4111-1111-1111-1111"


# The registry-vs-frontend-vs-producers drift gate lives in
# test_event_vocabulary.py, where BOTH sides are derived rather than transcribed
# (wave-3 finding 2: a hand-copied union let an empty intersection ship green).


def test_an_unregistered_type_never_streams() -> None:
    assert project(stored_event(event_type="internal.reconciliation_note")) is None


def test_the_envelope_matches_the_frontend_ledger_event_shape() -> None:
    event = stored_event(
        seq=4,
        event_type="pool.allocated",
        payload={"pool_key": "purchase", "amount_minor": 500, "journal_ids": [11, 12]},
    )
    public = project(event)
    assert public is not None
    assert public.seq == 4
    assert public.body == {
        "data": {"amountMinor": 500, "poolKey": "purchase"},
        "missionId": MISSION,
        "occurredAt": "2026-08-04T12:00:00+00:00",
        "proof": {
            "hash": event.event_hash.hex(),
            "journalIds": [11, 12],
            "traceId": "trace-1",
        },
        "schemaVersion": 1,
        "seq": 4,
        "type": "pool.allocated",
    }


def test_a_secret_canary_field_never_appears_anywhere_in_the_stream() -> None:
    public = project(
        stored_event(
            event_type="selection.completed",
            payload={
                CANARY: CANARY_VALUE,
                "scoring_policy_hash": "abc",
                "scoring_policy_version": "v1",
                "selected_provider_id": "legacybatch",
                "offers": [
                    {
                        CANARY: CANARY_VALUE,
                        "decision": "selected",
                        "price_minor": 1200,
                        "provider_id": "legacybatch",
                        "risk_adjusted_cost_minor": 1300,
                        "terms": [
                            {
                                CANARY: CANARY_VALUE,
                                "amount_minor": 100,
                                "name": "evidence_penalty",
                                "provenance": "cold-start default",
                            }
                        ],
                    }
                ],
            },
        )
    )
    assert public is not None
    serialized = json.dumps(public.body)
    assert CANARY not in serialized
    assert CANARY_VALUE not in serialized
    assert public.body["data"] == {
        "offers": [
            {
                "decision": "selected",
                "priceMinor": 1200,
                "providerId": "legacybatch",
                "riskAdjustedCostMinor": 1300,
                "terms": [
                    {
                        "amountMinor": 100,
                        "name": "evidence_penalty",
                        "provenance": "cold-start default",
                    }
                ],
            }
        ],
        "scoringPolicyHash": "abc",
        "scoringPolicyVersion": "v1",
        "selectedProviderId": "legacybatch",
    }


def test_whitelisted_fields_absent_from_the_payload_are_omitted() -> None:
    public = project(stored_event(event_type="pool.allocated", payload={"pool_key": "benchmark"}))
    assert public is not None
    assert public.body["data"] == {"poolKey": "benchmark"}


def test_approval_proof_fields_are_public_without_internal_merchant_details() -> None:
    proposed = project(
        stored_event(
            event_type="payment.proposed",
            payload={
                CANARY: CANARY_VALUE,
                "amount_minor": 1_200,
                "currency": "USD",
                "merchant": "legacybatch",
                "merchant_amount_digest": "sha256:merchant-amount",
                "merchant_id": "legacybatch",
                "rail": "rain_card",
                "state": "proposed",
            },
        )
    )
    escalated = project(
        stored_event(
            event_type="policy.escalated",
            payload={
                CANARY: CANARY_VALUE,
                "merchant_amount_digest": "sha256:merchant-amount",
                "proposal_version": 2,
                "triggers": ["human_approval_required"],
            },
        )
    )

    assert proposed is not None
    assert proposed.body["data"] == {
        "amountMinor": 1_200,
        "currency": "USD",
        "merchant": "legacybatch",
        "merchantAmountDigest": "sha256:merchant-amount",
        "rail": "rain_card",
        "state": "proposed",
    }
    assert escalated is not None
    assert escalated.body["data"] == {
        "merchantAmountDigest": "sha256:merchant-amount",
        "proposalVersion": 2,
        "triggers": ["human_approval_required"],
    }
    assert CANARY not in json.dumps((proposed.body, escalated.body))
    assert "merchant_id" not in proposed.body["data"]


def test_a_nested_whitelist_drops_non_object_items_and_non_list_values() -> None:
    public = project(
        stored_event(
            event_type="policy.blocked",
            payload={
                "amount_minor": 9700,
                "block_class": "security",
                "merchant": "giftcardhub",
                "verdict": "block",
                "rules": [{"name": "merchant_allowlisted", "result": "fail"}, "raw-string"],
            },
        )
    )
    assert public is not None
    assert public.body["data"]["rules"] == [{"name": "merchant_allowlisted", "result": "fail"}]

    malformed = project(
        stored_event(event_type="policy.evaluated", payload={"verdict": "allow", "rules": "oops"})
    )
    assert malformed is not None
    assert malformed.body["data"] == {"verdict": "allow"}


def test_a_projection_field_cannot_mix_object_and_list_contracts() -> None:
    with pytest.raises(ValueError, match="both an object and a list"):
        Field("mixed", "mixed", items=(), object_fields=())


def test_verification_explanation_projects_only_schema_locked_fields() -> None:
    public = project(
        stored_event(
            event_type="verification.completed",
            payload={
                "duration_seconds": 161,
                "quality_bp": 9_640,
                "state": "verified",
                "tickets_processed": 1_000,
                "llm_explanation": {
                    CANARY: CANARY_VALUE,
                    "source": "llm_explanation",
                    "role": "outcome_verifier",
                    "prompt_version": "outcome-v2",
                    "system_fingerprint": "fp-live",
                    "verification": {
                        CANARY: CANARY_VALUE,
                        "verdict": "pass",
                        "computed_quality_bp": 9_640,
                        "target_quality_bp": 9_500,
                        "elapsed_ms": 161_000,
                    },
                    "failure_categories": [],
                    "anomalies": [],
                    "flags": [],
                },
            },
        )
    )
    assert public is not None
    explanation = public.body["data"]["llmExplanation"]
    assert explanation == {
        "source": "llm_explanation",
        "role": "outcome_verifier",
        "promptVersion": "outcome-v2",
        "systemFingerprint": "fp-live",
        "verification": {
            "verdict": "pass",
            "computedQualityBp": 9_640,
            "targetQualityBp": 9_500,
            "elapsedMs": 161_000,
        },
        "failureCategories": [],
        "anomalies": [],
        "flags": [],
    }
    assert CANARY not in json.dumps(explanation)


def test_terminal_event_projects_optional_narration_read_model_without_changing_type() -> None:
    public = project(
        stored_event(
            event_type="mission.completed",
            payload={
                "status": "completed",
                "total_remaining_minor": 793,
                "total_spent_minor": 1207,
                "narration": {
                    "source": "llm_narration_read_model",
                    "role": "narrator",
                    "prompt_version": "narrator-v5",
                    "system_fingerprint": "fp-live",
                    "entries": [],
                    "mission_summary": "The ledger records completion.",
                    "flags": [],
                },
            },
        )
    )

    assert public is not None
    assert public.body["type"] == "mission.completed"
    assert public.body["data"] == {
        "status": "completed",
        "totalRemainingMinor": 793,
        "totalSpentMinor": 1207,
        "narration": {
            "source": "llm_narration_read_model",
            "role": "narrator",
            "promptVersion": "narrator-v5",
            "systemFingerprint": "fp-live",
            "entries": [],
            "missionSummary": "The ledger records completion.",
            "flags": [],
        },
    }


def test_payment_settled_passes_explorer_url_and_tx_hash_through() -> None:
    public = project(
        stored_event(
            event_type="payment.settled",
            payload={
                "amount_minor": 500,
                "card_auth_ref": None,
                "explorer_url": "https://testnet.monadexplorer.com/tx/0xabc",
                "provider_id": "exactflow",
                "rail": "x402",
                "state": "settled",
                "tx_hash": "0xabc",
            },
        )
    )
    assert public is not None
    assert public.body["data"]["explorerUrl"] == "https://testnet.monadexplorer.com/tx/0xabc"
    assert public.body["data"]["txHash"] == "0xabc"


def test_proof_trace_id_is_null_when_the_row_has_none() -> None:
    public = project(stored_event(trace_id=None))
    assert public is not None
    assert public.body["proof"]["traceId"] is None


def test_journal_ids_default_to_empty_and_reject_non_integers() -> None:
    absent = project(stored_event(payload={"pool_key": "purchase", "amount_minor": 1}))
    assert absent is not None
    assert absent.body["proof"]["journalIds"] == []

    malformed = project(stored_event(payload={"pool_key": "purchase", "journal_ids": "j-1"}))
    assert malformed is not None
    assert malformed.body["proof"]["journalIds"] == []

    mixed = project(
        stored_event(payload={"pool_key": "purchase", "journal_ids": [1, "two", True, 3]})
    )
    assert mixed is not None
    assert mixed.body["proof"]["journalIds"] == [1, 3]
