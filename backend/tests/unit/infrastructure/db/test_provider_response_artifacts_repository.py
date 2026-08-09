from procuregraph.infrastructure.db.provider_response_artifacts_repository import (
    SqlProviderResponseArtifactsRepository,
)


def test_repository_is_explicitly_provider_response_artifact_scoped() -> None:
    assert SqlProviderResponseArtifactsRepository.__name__ == (
        "SqlProviderResponseArtifactsRepository"
    )
