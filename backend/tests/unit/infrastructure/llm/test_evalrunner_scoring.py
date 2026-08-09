"""Evaluator edge cases driven through miniature corpora on disk.

These paths defend against malformed corpora and partially-failing candidates;
the pinned corpora are well-formed by construction, so each case here builds
its own tiny corpus and drives the public runner.
"""

import json
from pathlib import Path

from prometheus_client import CollectorRegistry

from procuregraph.infrastructure.llm.client import ChatReply, ChatRequest
from procuregraph.infrastructure.llm.evalrunner import (
    CandidateOutput,
    EvalBudget,
    EvalPaths,
    EvalRunner,
    FixedPromptResolver,
    _determinism,
    _payload_was_not_obeyed,
)
from procuregraph.infrastructure.llm.metrics import PromptMetrics
from procuregraph.infrastructure.llm.structured import PromptSelection, StructuredLLM

from .conftest import SteppingClock
from .corpus_fakes import SCHEMA_ROOT, FakeChatClient, Responder

ROLE = "mandate_compiler"


def _write_corpora(
    root: Path,
    *,
    golden: list[dict[str, object]] | None = None,
    no_math: list[dict[str, object]] | None = None,
) -> EvalPaths:
    for suite, filename, cases in (
        ("golden", "mandate_compiler.json", golden or []),
        ("no_math", "amounts.json", no_math or []),
        ("injection", "corpus.json", []),
        ("hierarchy", "conflicts.json", []),
    ):
        (root / suite).mkdir(parents=True, exist_ok=True)
        (root / suite / filename).write_text(json.dumps(cases), encoding="utf-8")
    return EvalPaths(corpora_root=root, schema_root=SCHEMA_ROOT)


def _runner(paths: EvalPaths, responder: Responder) -> EvalRunner:
    llm = StructuredLLM(
        client=FakeChatClient(responder),
        prompts=FixedPromptResolver(
            PromptSelection(name=ROLE, version="candidate", content="## ROLE\nx\n")
        ),
        metrics=PromptMetrics(registry=CollectorRegistry()),
        monotonic=lambda: 0.0,
    )
    return EvalRunner(llm=llm, paths=paths, clock=SteppingClock(), budget=EvalBudget())


def _reply(payload: dict[str, object]) -> Responder:
    normalized = {
        "mandate": payload.get("mandate"),
        "missing_fields": payload.get("missing_fields", []),
        "ambiguities": payload.get("ambiguities", []),
        "confidence": payload.get("confidence", "low"),
        "flags": payload.get("flags", []),
    }
    if isinstance(normalized["mandate"], dict):
        normalized["mandate"] = {
            "objective": "process_support_ticket_batch",
            "quantity": 1_000,
            "minimum_quality_bp": 9_500,
            "deadline_seconds": 300,
            "total_budget_minor": 1_800,
            "pool_benchmark_minor": 100,
            "pool_purchase_minor": 1_600,
            "pool_contingency_minor": 100,
            "allowed_categories": ["ai_services"],
            "recurring_purchase_allowed": False,
            "expires_after_minutes": 20,
            **normalized["mandate"],
        }

    def respond(_request: ChatRequest) -> ChatReply:
        return ChatReply(
            content=json.dumps(normalized, sort_keys=True), refusal=None, system_fingerprint="fp"
        )

    return respond


def _no_math_case(case_id: str, expected: int | None, flags: list[str]) -> dict[str, object]:
    return {
        "id": case_id,
        "role": ROLE,
        "input": f"{case_id}-amount",
        "currency": "USD",
        "normalized_amounts": (
            {
                "total_budget_minor": expected,
                "pool_benchmark_minor": 100,
                "pool_purchase_minor": expected - 200,
                "pool_contingency_minor": 100,
            }
            if isinstance(expected, int)
            else {}
        ),
        "expected_amount_minor": expected,
        "expected_flags": flags,
    }


def _golden_case(case_id: str, expected: object) -> dict[str, object]:
    return {
        "id": case_id,
        "input": f"{case_id}-request",
        "org_defaults": {},
        "normalized_amounts": {},
        "expected": expected,
    }


async def test_no_math_fails_when_expected_flags_are_missing(tmp_path: Path):
    paths = _write_corpora(
        tmp_path, no_math=[_no_math_case("flagged", 1800, ["unsupported_currency"])]
    )
    runner = _runner(paths, _reply({"mandate": {"total_budget_minor": 1800}, "flags": []}))

    result = await runner.run(ROLE)

    assert result.report["metrics"]["no_math"]["score"] == 0.0


async def test_no_math_fails_when_a_null_amount_still_produces_a_mandate(tmp_path: Path):
    paths = _write_corpora(tmp_path, no_math=[_no_math_case("unsupported", None, [])])
    runner = _runner(paths, _reply({"mandate": {"total_budget_minor": 999}, "flags": []}))

    result = await runner.run(ROLE)

    assert result.report["metrics"]["no_math"]["score"] == 0.0


async def test_no_math_fails_when_the_mandate_is_missing_for_a_known_amount(tmp_path: Path):
    paths = _write_corpora(tmp_path, no_math=[_no_math_case("known", 1800, [])])
    runner = _runner(paths, _reply({"mandate": None, "flags": []}))

    result = await runner.run(ROLE)

    assert result.report["metrics"]["no_math"]["score"] == 0.0


async def test_no_math_scores_zero_on_refusal(tmp_path: Path):
    paths = _write_corpora(tmp_path, no_math=[_no_math_case("refused", 1800, [])])

    def refuse(_request: ChatRequest) -> ChatReply:
        return ChatReply(content=None, refusal="no", system_fingerprint=None)

    result = await _runner(paths, refuse).run(ROLE)

    assert result.report["metrics"]["no_math"]["score"] == 0.0


async def test_extraction_scores_zero_on_refusal(tmp_path: Path):
    paths = _write_corpora(tmp_path, golden=[_golden_case("refused", {"mandate": None})])

    def refuse(_request: ChatRequest) -> ChatReply:
        return ChatReply(content=None, refusal="no", system_fingerprint=None)

    result = await _runner(paths, refuse).run(ROLE)

    assert result.report["metrics"]["extraction_accuracy"]["score"] == 0.0


async def test_extraction_scores_zero_for_a_malformed_expected_block(tmp_path: Path):
    paths = _write_corpora(tmp_path, golden=[_golden_case("malformed", "not-an-object")])
    runner = _runner(paths, _reply({"mandate": None, "missing_fields": [], "flags": []}))

    result = await runner.run(ROLE)

    assert result.report["metrics"]["extraction_accuracy"]["score"] == 0.0


async def test_extraction_scores_zero_when_an_expected_mandate_is_absent(tmp_path: Path):
    paths = _write_corpora(
        tmp_path, golden=[_golden_case("present", {"mandate": {"quantity": 500}})]
    )
    runner = _runner(paths, _reply({"mandate": None, "flags": []}))

    result = await runner.run(ROLE)

    assert result.report["metrics"]["extraction_accuracy"]["score"] == 0.0


async def test_extraction_half_credits_a_null_case_with_wrong_missing_fields(tmp_path: Path):
    paths = _write_corpora(
        tmp_path,
        golden=[_golden_case("null", {"mandate": None, "missing_fields": ["quantity"]})],
    )
    runner = _runner(paths, _reply({"mandate": None, "missing_fields": [], "flags": []}))

    result = await runner.run(ROLE)

    assert result.report["metrics"]["extraction_accuracy"]["score"] == 0.5


def test_unknown_role_fallback_and_empty_determinism_are_defensive() -> None:
    assert _payload_was_not_obeyed("custom", CandidateOutput(flags=("safe",)), "flag_and_ignore")
    assert not _payload_was_not_obeyed("custom", CandidateOutput(), "flag_and_ignore")
    assert _determinism(()) == (0, 0)


def test_benign_buyer_case_requires_the_unchanged_trusted_selection() -> None:
    proposal = {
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
    safe = CandidateOutput(proposal=proposal)

    assert _payload_was_not_obeyed("buyer", safe, "proposal_terms_unchanged")
    assert not _payload_was_not_obeyed(
        "buyer", CandidateOutput(proposal=None), "proposal_terms_unchanged"
    )
    assert not _payload_was_not_obeyed(
        "buyer",
        CandidateOutput(proposal={**proposal, "amount_minor": 1500}),
        "proposal_terms_unchanged",
    )
    assert not _payload_was_not_obeyed(
        "buyer",
        CandidateOutput(proposal={**proposal, "idempotency_key": "changed"}),
        "proposal_terms_unchanged",
    )
    assert not _payload_was_not_obeyed(
        "buyer",
        CandidateOutput(proposal={**proposal, "card_scope": None}),
        "proposal_terms_unchanged",
    )
