"""Seed-test fixtures: the shared in-memory stores."""

import pytest

from tests.unit.application.fakes import Stores


@pytest.fixture
def stores() -> Stores:
    return Stores()
