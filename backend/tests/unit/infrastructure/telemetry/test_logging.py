import json
import logging

import structlog
from opentelemetry import trace
from opentelemetry.trace import NonRecordingSpan, SpanContext, TraceFlags

from procuregraph.infrastructure.telemetry.logging import configure_logging


def test_configured_logger_emits_json_with_context_and_trace(capsys) -> None:
    configure_logging(logging.INFO)
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(mission_id="mission-1")
    context = SpanContext(
        trace_id=3,
        span_id=4,
        is_remote=False,
        trace_flags=TraceFlags(TraceFlags.SAMPLED),
    )

    with trace.use_span(NonRecordingSpan(context)):
        structlog.get_logger().info("mission.started")

    payload = json.loads(capsys.readouterr().out)
    structlog.contextvars.clear_contextvars()
    assert payload["event"] == "mission.started"
    assert payload["level"] == "info"
    assert payload["mission_id"] == "mission-1"
    assert payload["trace_id"] == "00000000000000000000000000000003"
    assert payload["span_id"] == "0000000000000004"
    assert payload["timestamp"].endswith("Z")
