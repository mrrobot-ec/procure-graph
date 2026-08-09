"""Public event value delivered by ledger-stream projections."""

from dataclasses import dataclass

from procuregraph.domain.evidence.hashing import JsonValue


@dataclass(frozen=True)
class PublicEvent:
    seq: int
    body: dict[str, JsonValue]
