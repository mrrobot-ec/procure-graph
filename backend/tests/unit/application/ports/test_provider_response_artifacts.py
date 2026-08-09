"""Bounded provider-response artifacts preserve one exact JSON parse input."""

from __future__ import annotations

from collections.abc import Mapping
from typing import cast
from uuid import UUID

import pytest

from procuregraph.application.ports.provider_response_artifacts import (
    MAX_PROVIDER_RESPONSE_BYTES,
    InvalidProviderResponseArtifactError,
    ProviderResponseArtifact,
)
from procuregraph.domain.shared.ids import AttemptId

ARTIFACT = UUID(int=1)
ATTEMPT = AttemptId(UUID(int=2))


def test_a_json_object_is_canonicalized_into_an_immutable_artifact() -> None:
    artifact = ProviderResponseArtifact.from_response(
        artifact_id=ARTIFACT,
        attempt_id=ATTEMPT,
        external_ref="auth-1",
        response={"z": [1, True], "a": "note"},
    )
    assert artifact.id == ARTIFACT
    assert artifact.attempt_id == ATTEMPT
    assert artifact.payload == {"a": "note", "z": [1, True]}


@pytest.mark.parametrize("response", [{"value": object()}, {"value": float("nan")}])
def test_non_json_values_are_rejected(response: Mapping[str, object]) -> None:
    with pytest.raises(InvalidProviderResponseArtifactError, match="JSON object"):
        ProviderResponseArtifact.from_response(
            artifact_id=ARTIFACT,
            attempt_id=ATTEMPT,
            external_ref="auth-1",
            response=response,
        )


def test_non_object_and_oversized_inputs_are_rejected() -> None:
    with pytest.raises(InvalidProviderResponseArtifactError, match="JSON object"):
        ProviderResponseArtifact.from_response(
            artifact_id=ARTIFACT,
            attempt_id=ATTEMPT,
            external_ref="auth-1",
            response=cast("Mapping[str, object]", ["not", "an", "object"]),
        )
    with pytest.raises(InvalidProviderResponseArtifactError, match="exceeds"):
        ProviderResponseArtifact.from_response(
            artifact_id=ARTIFACT,
            attempt_id=ATTEMPT,
            external_ref="auth-1",
            response={"body": "x" * MAX_PROVIDER_RESPONSE_BYTES},
        )
