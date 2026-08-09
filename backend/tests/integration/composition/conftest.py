"""Reuse the DB suite's migrated container: one postgres per session, not two."""

from __future__ import annotations

from tests.integration.db.conftest import (  # noqa: F401 - re-exported fixtures
    database_url,
    migrated_database,
    postgres_container,
)
