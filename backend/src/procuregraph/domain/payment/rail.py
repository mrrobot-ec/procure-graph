"""Rail vocabulary: which payment rail executes a proposal."""

from __future__ import annotations

from enum import StrEnum


class Rail(StrEnum):
    X402 = "x402"
    RAIN_CARD = "rain_card"
