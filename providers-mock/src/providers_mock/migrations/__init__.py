"""Provider-owned database migrations run before the application role starts."""

from .bootstrap import migrate

__all__ = ["migrate"]
