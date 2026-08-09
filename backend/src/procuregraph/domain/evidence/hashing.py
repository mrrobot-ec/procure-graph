"""Canonical JSON (RFC 8785-style) and the sha256 envelope hash (design/02 §8).

Implemented once, property-tested; every ledger hash in the system comes
from this module. Floats are refused — money is integer minor units.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC

from procuregraph.domain.evidence.envelope import EventEnvelope
from procuregraph.domain.evidence.errors import CanonicalizationError

type JsonValue = bool | int | str | list["JsonValue"] | dict[str, "JsonValue"] | None


def canonical_json(value: JsonValue) -> str:
    """Serialize with sorted keys, no whitespace, no ASCII escaping — deterministically."""
    _validate(value)
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def hash_envelope(envelope: EventEnvelope) -> bytes:
    """sha256(canonical_json(envelope)) — the canonical ledger hash input."""
    body: dict[str, JsonValue] = {
        "hash_version": envelope.hash_version,
        "prev_hash": envelope.prev_hash.hex() if envelope.prev_hash is not None else None,
        "mission_id": str(envelope.mission_id),
        "seq": envelope.seq,
        "type": envelope.event_type,
        "schema_version": envelope.schema_version,
        "causation_id": envelope.causation_id,
        "task_id": str(envelope.task_id) if envelope.task_id is not None else None,
        "payment_id": str(envelope.payment_id) if envelope.payment_id is not None else None,
        "occurred_at": envelope.occurred_at.astimezone(UTC).isoformat(),
        "payload": dict(envelope.payload),
    }
    return hashlib.sha256(canonical_json(body).encode("utf-8")).digest()


def _validate(value: JsonValue) -> None:
    if value is None or isinstance(value, bool | str):
        return
    if isinstance(value, int):
        return
    if isinstance(value, list):
        for item in value:
            _validate(item)
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise CanonicalizationError(f"object keys must be strings, got {key!r}")
            _validate(item)
        return
    raise CanonicalizationError(f"value {value!r} is not canonically serializable")
