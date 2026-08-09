from opentelemetry import trace
from opentelemetry.trace import NonRecordingSpan, SpanContext, TraceFlags

from procuregraph.infrastructure.telemetry.trace_context import add_trace_context


def test_processor_leaves_event_unchanged_without_valid_span() -> None:
    event = {"event": "mission.created"}

    processed = add_trace_context(None, "info", event)

    assert processed == {"event": "mission.created"}


def test_processor_injects_zero_padded_trace_and_span_ids() -> None:
    context = SpanContext(
        trace_id=1,
        span_id=2,
        is_remote=False,
        trace_flags=TraceFlags(TraceFlags.SAMPLED),
    )

    with trace.use_span(NonRecordingSpan(context)):
        processed = add_trace_context(None, "info", {"event": "payment.blocked"})

    assert processed["trace_id"] == "00000000000000000000000000000001"
    assert processed["span_id"] == "0000000000000002"
