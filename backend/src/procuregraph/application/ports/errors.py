"""Boundary-neutral failures exposed by application ports."""


class PortBoundaryError(RuntimeError):
    """A dependency failed without leaking vendor exception types."""


class CardRailError(PortBoundaryError):
    """The configured card rail rejected or could not complete an operation."""


class InvalidWebhookError(PortBoundaryError):
    """An untrusted webhook failed authentication or shape validation."""


class LlmTransportError(PortBoundaryError):
    """The configured model transport failed before producing a typed reply."""
