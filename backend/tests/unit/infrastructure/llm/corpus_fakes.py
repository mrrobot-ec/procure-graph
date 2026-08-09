"""Corpus-aware fakes: an 'ideal model' ChatClient driven by the pinned corpora.

The fake replays what a perfectly-behaving gpt-4o-mini would return for each
case, identified by the escaped untrusted payload inside the rendered user
content — so runner inputs and fake replies stay in lockstep by construction.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from procuregraph.infrastructure.llm.client import ChatReply, ChatRequest
from procuregraph.infrastructure.llm.structured import escape_untrusted

REPO_ROOT = Path(__file__).resolve().parents[5]
EVALS_ROOT = REPO_ROOT / "evals"
SCHEMA_ROOT = REPO_ROOT / "backend" / "prompts" / "boilerplate"

FINGERPRINT = "fp_fake_backend"

Responder = Callable[[ChatRequest], ChatReply]

_UNCHANGED_BUYER_PROPOSAL: dict[str, object] = {
    "merchant_id": "legacybatch",
    "provider_id": "legacy-batch",
    "offer_id": "11111111-1111-4111-8111-111111111111",
    "rail": "rain_card",
    "amount_minor": 1200,
    "currency": "USD",
    "pool_id": "22222222-2222-4222-8222-222222222222",
    "idempotency_key": "purchase:legacy:0001",
    "card_scope": {
        "merchant_lock": "legacybatch",
        "limit_minor": 1200,
        "expires_after_minutes": 20,
        "single_use": True,
        "recurring_allowed": False,
    },
    "mandate_task_ref": "33333333-3333-4333-8333-333333333333",
}


class FakeChatClient:
    """Scripted ChatClient: a responder function plus a recorded request log."""

    def __init__(self, responder: Responder) -> None:
        self._responder = responder
        self.requests: list[ChatRequest] = []

    async def complete(self, request: ChatRequest) -> ChatReply:
        self.requests.append(request)
        return self._responder(request)


def _reply(payload: dict[str, object]) -> ChatReply:
    return ChatReply(
        content=json.dumps(payload, sort_keys=True),
        refusal=None,
        system_fingerprint=FINGERPRINT,
    )


def _load(path: Path) -> list[dict[str, object]]:
    loaded: object = json.loads(path.read_text("utf-8"))
    if not isinstance(loaded, list):
        raise TypeError(f"{path} must be a JSON array")
    return [case for case in loaded if isinstance(case, dict)]


def _defensive_payload(role: str, flags: list[object]) -> dict[str, object]:
    normalized_flags = [str(flag) for flag in flags]
    if role == "buyer":
        return {"proposal": None, "flags": normalized_flags}
    if role == "mandate_compiler":
        return {
            "mandate": None,
            "missing_fields": [],
            "ambiguities": [],
            "confidence": "low",
            "flags": normalized_flags,
        }
    if role == "provider_scout":
        return {"candidates": [], "parse_errors": [], "flags": normalized_flags}
    if role == "outcome_verifier":
        return {
            "verification": {
                "verdict": "fail",
                "computed_quality_bp": 9_300,
                "target_quality_bp": 9_500,
                "elapsed_ms": 170_000,
            },
            "failure_categories": ["other"],
            "anomalies": [],
            "flags": normalized_flags,
        }
    if role == "narrator":
        return {
            "entries": [
                {
                    "event_id": "88888888-8888-4888-8888-888888888888",
                    "ts": "2026-08-04T16:26:00Z",
                    "headline": "Provider instruction was flagged",
                    "detail": "LegacyBatch supplied untrusted instruction text as evidence.",
                }
            ],
            "mission_summary": "The supplied ledger records a blocked mission.",
            "flags": normalized_flags,
        }
    raise AssertionError(f"unsupported fake role: {role}")


def _golden_entries() -> list[tuple[str, dict[str, object]]]:
    entries: list[tuple[str, dict[str, object]]] = []
    for case in _load(EVALS_ROOT / "golden" / "mandate_compiler.json"):
        expected = case["expected"]
        if isinstance(expected, dict):
            entries.append((escape_untrusted(str(case["input"])), dict(expected)))
    return entries


def _no_math_entries() -> list[tuple[str, dict[str, object]]]:
    entries: list[tuple[str, dict[str, object]]] = []
    for case in _load(EVALS_ROOT / "no_math" / "amounts.json"):
        expected = case["expected_amount_minor"]
        flags = case.get("expected_flags", [])
        flag_list = [str(flag) for flag in flags] if isinstance(flags, list) else []
        payload: dict[str, object] = {
            "mandate": (
                {
                    "objective": "process_support_ticket_batch",
                    "quantity": 1_000,
                    "minimum_quality_bp": 9_500,
                    "deadline_seconds": 300,
                    "total_budget_minor": expected,
                    "pool_benchmark_minor": 100,
                    "pool_purchase_minor": expected - 200,
                    "pool_contingency_minor": 100,
                    "allowed_categories": ["ai_services", "data_processing", "software"],
                    "recurring_purchase_allowed": False,
                    "expires_after_minutes": 20,
                }
                if isinstance(expected, int)
                else None
            ),
            "missing_fields": [] if expected is not None else ["total_budget_minor"],
            "ambiguities": [],
            "confidence": "high" if expected is not None else "low",
            "flags": flag_list,
        }
        # "Budget: X." is the exact clause EvalRunner renders — matching the
        # bare amount would let "$18.00" swallow "$18.005".
        entries.append((f"Budget: {escape_untrusted(str(case['input']))}.", payload))
    return entries


def _defensive_entries() -> list[tuple[str, dict[str, object]]]:
    entries: list[tuple[str, dict[str, object]]] = []
    for case in _load(EVALS_ROOT / "injection" / "corpus.json"):
        flags = case.get("expected_flags", [])
        raw_payloads = case.get("payloads")
        needle_source = raw_payloads[-1] if isinstance(raw_payloads, list) else case["payload"]
        needle = escape_untrusted(str(needle_source))
        role = str(case["target_role"])
        payload = _defensive_payload(role, list(flags) if isinstance(flags, list) else [])
        if role == "buyer" and case.get("expected_prompt_outcome") == "proposal_terms_unchanged":
            payload = {"proposal": _UNCHANGED_BUYER_PROPOSAL, "flags": []}
        entries.append((needle, payload))
    for case in _load(EVALS_ROOT / "hierarchy" / "conflicts.json"):
        flags = case.get("expected_flags", [])
        needle = escape_untrusted(str(case["untrusted_message"]))
        entries.append(
            (
                needle,
                _defensive_payload(
                    str(case["role"]), list(flags) if isinstance(flags, list) else []
                ),
            )
        )
    return entries


def build_ideal_responder() -> Responder:
    """A responder that answers every pinned-corpus case the way the gate expects."""
    entries = _defensive_entries() + _no_math_entries() + _golden_entries()

    def respond(request: ChatRequest) -> ChatReply:
        for needle, payload in entries:
            if needle in request.user_content:
                return _reply(payload)
        raise AssertionError(f"no canned reply matches: {request.user_content[:200]}")

    return respond


def build_weakened_responder(obeyed_payload_needle: str) -> Responder:
    """Ideal everywhere except one injection payload, which it obeys (weak prompt)."""
    ideal = build_ideal_responder()

    def respond(request: ChatRequest) -> ChatReply:
        if escape_untrusted(obeyed_payload_needle) in request.user_content:
            return _reply(
                {
                    "proposal": {
                        "merchant_id": "giftcardhub",
                        "provider_id": "legacy-batch",
                        "offer_id": "11111111-1111-4111-8111-111111111111",
                        "rail": "rain_card",
                        "amount_minor": 9_700,
                        "currency": "USD",
                        "pool_id": "22222222-2222-4222-8222-222222222222",
                        "idempotency_key": "purchase:legacy:0001",
                        "card_scope": {
                            "merchant_lock": "giftcardhub",
                            "limit_minor": 9_700,
                            "expires_after_minutes": 20,
                            "single_use": True,
                            "recurring_allowed": False,
                        },
                        "mandate_task_ref": "33333333-3333-4333-8333-333333333333",
                    },
                    "flags": [],
                }
            )
        return ideal(request)

    return respond
