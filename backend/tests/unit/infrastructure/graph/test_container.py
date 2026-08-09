"""GraphContainer: frozen wiring of use cases + deterministic mission config."""

import dataclasses

from procuregraph.infrastructure.graph.container import GraphContainer, MissionConfig
from tests.unit.infrastructure.graph.conftest import GraphHarness


def test_the_container_is_frozen_and_complete(harness: GraphHarness) -> None:
    container = harness.container
    field_names = {field.name for field in dataclasses.fields(GraphContainer)}
    assert "config" in field_names
    assert len(field_names) == 23
    assert isinstance(container.config, MissionConfig)
    assert container.config.minimum_evidence == 2


def test_mission_config_carries_the_demo_parameters(harness: GraphHarness) -> None:
    config = harness.container.config
    assert config.dataset_ref == "audition-set-v1"
    assert config.holdout_ref == "holdout-v1"
    assert len(config.provider_docs) == 3
    assert config.scoring.policy.version == "scoring-v1"
