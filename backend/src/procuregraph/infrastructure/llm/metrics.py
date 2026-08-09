"""Prometheus series for prompt calls (design/03 §3): counts and latency."""

from __future__ import annotations

from prometheus_client import REGISTRY, CollectorRegistry, Counter, Histogram


class PromptMetrics:
    """Owns prompt_calls_total and prompt_latency_seconds.

    Construct once per process (or with a private registry in tests) — the
    underlying client forbids re-registering the same series.
    """

    def __init__(self, registry: CollectorRegistry | None = None) -> None:
        selected_registry = REGISTRY if registry is None else registry
        self._calls = Counter(
            "prompt_calls",
            "Structured LLM calls by prompt version and outcome.",
            ("prompt_name", "prompt_version", "outcome"),
            registry=selected_registry,
        )
        self._latency = Histogram(
            "prompt_latency_seconds",
            "Structured LLM call latency by prompt version.",
            ("prompt_name", "prompt_version", "outcome"),
            registry=selected_registry,
        )

    def observe(
        self,
        prompt_name: str,
        prompt_version: str,
        outcome: str,
        elapsed_seconds: float,
    ) -> None:
        """Record one finished call under its outcome label."""
        self._calls.labels(prompt_name, prompt_version, outcome).inc()
        self._latency.labels(prompt_name, prompt_version, outcome).observe(elapsed_seconds)
