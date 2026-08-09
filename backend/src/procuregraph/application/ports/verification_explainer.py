"""Interpretive explanation port for already-graded verification facts."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol


@dataclass(frozen=True, slots=True)
class GradedVerificationFacts:
    """Numbers and verdict computed by deterministic verification code."""

    verdict: Literal["pass", "fail"]
    computed_quality_bp: int
    target_quality_bp: int
    elapsed_ms: int


@dataclass(frozen=True, slots=True)
class VerificationExplanation:
    """Schema-validated LLM interpretation with prompt provenance."""

    facts: GradedVerificationFacts
    failure_categories: tuple[str, ...]
    anomalies: tuple[str, ...]
    flags: tuple[str, ...]
    prompt_version: str
    system_fingerprint: str | None


class VerificationExplainerPort(Protocol):
    """Explain graded facts without recomputing or replacing them."""

    async def explain(
        self,
        facts: GradedVerificationFacts,
        sample_outputs: tuple[str, ...],
    ) -> VerificationExplanation:
        """Return an interpretation whose copied facts exactly match the input."""
        ...
