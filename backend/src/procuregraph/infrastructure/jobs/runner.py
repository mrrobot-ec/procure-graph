"""AsyncioJobRunner: named fire-and-track background jobs for the API process."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

import structlog

_logger = structlog.get_logger()


@dataclass
class AsyncioJobRunner:
    """Runs named jobs as asyncio tasks; one name runs at most once concurrently."""

    _tasks: dict[str, asyncio.Task[None]] = field(default_factory=dict, init=False)

    def schedule(self, name: str, run: Callable[[], Awaitable[None]]) -> None:
        """Start the job unless one with the same name is still running."""
        existing = self._tasks.get(name)
        if existing is not None and not existing.done():
            return
        task = asyncio.ensure_future(run())
        task.set_name(name)
        self._tasks[name] = task
        task.add_done_callback(lambda finished: self._finished(name, finished))

    def running(self, name: str) -> bool:
        task = self._tasks.get(name)
        return task is not None and not task.done()

    async def stop(self) -> None:
        """Cancel every tracked job and wait for them to settle."""
        tasks = tuple(self._tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._tasks.clear()

    def _finished(self, name: str, task: asyncio.Task[None]) -> None:
        self._tasks.pop(name, None)
        if task.cancelled():
            return
        error = task.exception()
        if error is not None:
            _logger.error(
                "jobs.background_job_failed",
                job=name,
                error_type=type(error).__name__,
            )
