"""Typed failures raised by the mock Rain boundary."""


class RainMockError(Exception):
    """Root for deterministic mock-Rain failures."""


class MissingIdempotencyKeyError(RainMockError, ValueError):
    """A side-effecting card operation omitted its mandatory key."""


class IdempotencyConflictError(RainMockError):
    """An existing key was reused for a different operation."""


class CardNotFoundError(RainMockError, KeyError):
    """A card reference is unknown to the mock store."""


class TransactionNotFoundError(RainMockError, KeyError):
    """A transaction reference is unknown to the mock store."""


class InvalidCardStateError(RainMockError):
    """A lifecycle operation is invalid for the card's current state."""


class WebhookVerificationError(RainMockError, ValueError):
    """Root for untrusted webhook delivery failures."""


class WebhookSignatureError(WebhookVerificationError):
    """A webhook signature is absent or does not authenticate the body."""


class WebhookTimestampError(WebhookVerificationError):
    """A webhook timestamp is absent, invalid, or outside the replay window."""


class WebhookPayloadError(WebhookVerificationError):
    """An authenticated webhook body has an invalid event shape."""
