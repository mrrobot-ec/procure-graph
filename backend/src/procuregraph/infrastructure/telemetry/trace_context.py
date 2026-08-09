from opentelemetry import trace
from structlog.typing import EventDict, WrappedLogger


def add_trace_context(
    _logger: WrappedLogger,
    _method_name: str,
    event_dict: EventDict,
) -> EventDict:
    """Add the active OpenTelemetry identifiers to a structlog event."""
    # EventDict is structlog's adapter-boundary mapping and is intentionally mutated in place.
    context = trace.get_current_span().get_span_context()
    if context.is_valid:
        event_dict["trace_id"] = format(context.trace_id, "032x")
        event_dict["span_id"] = format(context.span_id, "016x")
    return event_dict
