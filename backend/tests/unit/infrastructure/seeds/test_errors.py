"""Seed errors: one typed hierarchy under SeedError."""

from procuregraph.infrastructure.seeds.errors import DemoAgentFixtureError, SeedError


def test_fixture_errors_are_seed_errors() -> None:
    error = DemoAgentFixtureError("bad fixture")
    assert isinstance(error, SeedError)
    assert str(error) == "bad fixture"
