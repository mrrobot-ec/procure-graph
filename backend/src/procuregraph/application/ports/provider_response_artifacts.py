"""Bounded, durable parse inputs returned by a payment provider."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol, cast
from uuid import UUID

from procuregraph.domain.evidence.hashing import JsonValue
from procuregraph.domain.shared.ids import AttemptId

MAX_PROVIDER_RESPONSE_BYTES = 64 * 1024


class InvalidProviderResponseArtifactError(ValueError):
    """The provider response is not a bounded JSON object and cannot be persisted."""


@dataclass(frozen=True, slots=True)
class ProviderResponseArtifact:
    """The exact, bounded JSON object later supplied to the buyer-side parser."""

    id: UUID
    attempt_id: AttemptId
    external_ref: str
    payload: Mapping[str, JsonValue]

    @classmethod
    def from_response(
        cls,
        *,
        artifact_id: UUID,
        attempt_id: AttemptId,
        external_ref: str,
        response: Mapping[str, object],
    ) -> ProviderResponseArtifact:
        try:
            encoded = json.dumps(
                response,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
                allow_nan=False,
            ).encode("utf-8")
            decoded = json.loads(encoded)
        except (TypeError, ValueError) as error:
            raise InvalidProviderResponseArtifactError(
                "provider response must be a JSON object"
            ) from error
        if not isinstance(decoded, dict):
            raise InvalidProviderResponseArtifactError("provider response must be a JSON object")
        if len(encoded) > MAX_PROVIDER_RESPONSE_BYTES:
            raise InvalidProviderResponseArtifactError(
                f"provider response exceeds {MAX_PROVIDER_RESPONSE_BYTES} bytes"
            )
        return cls(
            id=artifact_id,
            attempt_id=attempt_id,
            external_ref=external_ref,
            payload=cast("Mapping[str, JsonValue]", decoded),
        )


class ProviderResponseArtifactsRepository(Protocol):
    async def add(self, artifact: ProviderResponseArtifact) -> None: ...

    async def get(self, artifact_id: UUID) -> ProviderResponseArtifact | None: ...

    async def for_attempt(self, attempt_id: AttemptId) -> ProviderResponseArtifact | None: ...
