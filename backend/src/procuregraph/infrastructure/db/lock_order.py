"""Pure helpers for assembling the database's global UUID lock order."""

from __future__ import annotations

from collections.abc import Iterable
from uuid import UUID


def ordered_account_ids(values: Iterable[UUID]) -> tuple[UUID, ...]:
    """Order account locks by UUID numeric value, independent of input order."""
    return tuple(sorted(values, key=lambda value: value.int))


__all__ = ["ordered_account_ids"]
