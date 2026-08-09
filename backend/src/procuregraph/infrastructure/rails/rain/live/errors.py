"""Typed transport and protocol failures for the live Rain boundary."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

_BAD_REQUEST: Final = 400


class RainLiveError(Exception):
    """Root failure for live Rain transport and response handling."""


class RainTransportError(RainLiveError):
    """Rain could not be reached or timed out before a definitive response."""


@dataclass(frozen=True, slots=True)
class RainApiError(RainLiveError):
    """Rain returned a definitive non-success response."""

    status_code: int
    error: str
    message: str
    raw_body: str = ""

    def __str__(self) -> str:
        return f"Rain API {self.status_code} {self.error}: {self.message}"


class RainProtocolError(RainLiveError, ValueError):
    """Rain returned a success body that does not satisfy the mapped contract."""


def inactive_card_error(error: BaseException | None) -> RainApiError | None:
    """Return Rain's error only when it definitively proves the card is inactive."""
    if (
        isinstance(error, RainApiError)
        and error.status_code == _BAD_REQUEST
        and " is not active" in error.message
    ):
        return error
    return None


__all__ = [
    "RainApiError",
    "RainLiveError",
    "RainProtocolError",
    "RainTransportError",
    "inactive_card_error",
]
