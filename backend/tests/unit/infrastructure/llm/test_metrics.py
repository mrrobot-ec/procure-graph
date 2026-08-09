"""Prometheus series names and labels match design/03 §3 exactly."""

from prometheus_client import CollectorRegistry

from procuregraph.infrastructure.llm.metrics import PromptMetrics


def test_observe_records_counter_and_latency(registry: CollectorRegistry):
    metrics = PromptMetrics(registry=registry)

    metrics.observe("buyer", "buyer-v1", "ok", 0.25)
    metrics.observe("buyer", "buyer-v1", "ok", 0.05)
    metrics.observe("buyer", "buyer-v1", "refusal", 0.10)

    calls = registry.get_sample_value(
        "prompt_calls_total",
        {"prompt_name": "buyer", "prompt_version": "buyer-v1", "outcome": "ok"},
    )
    refusals = registry.get_sample_value(
        "prompt_calls_total",
        {"prompt_name": "buyer", "prompt_version": "buyer-v1", "outcome": "refusal"},
    )
    latency_count = registry.get_sample_value(
        "prompt_latency_seconds_count",
        {"prompt_name": "buyer", "prompt_version": "buyer-v1", "outcome": "ok"},
    )
    latency_sum = registry.get_sample_value(
        "prompt_latency_seconds_sum",
        {"prompt_name": "buyer", "prompt_version": "buyer-v1", "outcome": "ok"},
    )
    assert calls == 2.0
    assert refusals == 1.0
    assert latency_count == 2.0
    assert latency_sum is not None
    assert abs(latency_sum - 0.30) < 1e-9
