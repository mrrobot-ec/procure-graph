"""Persistence-boundary row shape shared by explicit aggregate converters."""

from __future__ import annotations

from collections.abc import Mapping

from sqlalchemy.engine import RowMapping

type PersistenceRow = Mapping[str, object] | RowMapping

__all__ = ["PersistenceRow"]
