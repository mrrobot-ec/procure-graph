"""Typed errors raised by the idempotent demo-seed bootstrap."""

from __future__ import annotations


class SeedError(RuntimeError):
    """Base class for every seeds-package error."""


class DemoAgentFixtureError(SeedError):
    """The DEMO-FIXTURE files or their Tier-1 checks are invalid; seeding aborts."""
