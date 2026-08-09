"""Verification explanation types retain deterministic grading facts."""

from procuregraph.application.ports.verification_explainer import (
    GradedVerificationFacts,
    VerificationExplanation,
)


def test_explanation_carries_facts_and_prompt_provenance_separately() -> None:
    facts = GradedVerificationFacts(
        verdict="pass",
        computed_quality_bp=9_640,
        target_quality_bp=9_500,
        elapsed_ms=2,
    )
    explanation = VerificationExplanation(
        facts=facts,
        failure_categories=(),
        anomalies=(),
        flags=(),
        prompt_version="outcome-verifier-v1",
        system_fingerprint="fp-1",
    )

    assert explanation.facts.verdict == "pass"
    assert explanation.facts.computed_quality_bp == 9_640
    assert explanation.prompt_version == "outcome-verifier-v1"
