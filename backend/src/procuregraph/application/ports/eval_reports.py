"""Prompt evaluation report persistence value."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field


@dataclass(frozen=True)
class EvalReport:
    metrics: Mapping[str, float]
    determinism_runs: int
    determinism_passes: int
    raw: Mapping[str, str] = field(default_factory=dict)
