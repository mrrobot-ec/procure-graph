"""Typed failures raised while translating x402 wire data."""


class X402AdapterError(RuntimeError):
    """Base error for exceptional x402 adapter failures."""


class InvalidChallengeError(X402AdapterError):
    """The PAYMENT-REQUIRED header is not a valid x402 v2 challenge."""


class UnsupportedOfferError(X402AdapterError):
    """The challenge has no supported exact Monad USDC offer."""
