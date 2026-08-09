"""Deterministic identifiers for replayable mock-Rain scenarios."""

from uuid import NAMESPACE_URL, UUID, uuid5


class SeededIdGenerator:
    """Generate uuid5 values from one mission seed and a monotonic counter."""

    def __init__(self, mission_seed: str) -> None:
        if not mission_seed:
            raise ValueError("mission seed is required")
        self._mission_seed = mission_seed
        self._counter = 0

    def new_id(self) -> UUID:
        """Return the next deterministic UUID for this mission."""
        self._counter += 1
        return uuid5(NAMESPACE_URL, f"{self._mission_seed}:{self._counter}")
