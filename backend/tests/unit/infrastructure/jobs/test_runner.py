"""AsyncioJobRunner: runs, dedups by name, contains failures, stops cleanly."""

import asyncio
from collections.abc import Callable

from procuregraph.infrastructure.jobs.runner import AsyncioJobRunner


async def wait_until(predicate: Callable[[], bool], timeout: float = 2.0) -> None:
    async with asyncio.timeout(timeout):
        while not predicate():
            await asyncio.sleep(0.001)


async def test_a_scheduled_job_runs_to_completion() -> None:
    runner = AsyncioJobRunner()
    ran = asyncio.Event()

    async def job() -> None:
        ran.set()

    runner.schedule("job-1", job)
    await asyncio.wait_for(ran.wait(), timeout=2)
    await wait_until(lambda: not runner.running("job-1"))


async def test_the_same_name_never_runs_twice_concurrently() -> None:
    runner = AsyncioJobRunner()
    release = asyncio.Event()
    starts = {"count": 0}

    async def job() -> None:
        starts["count"] += 1
        await release.wait()

    runner.schedule("job-1", job)
    await wait_until(lambda: starts["count"] == 1)
    runner.schedule("job-1", job)
    assert runner.running("job-1")
    release.set()
    await wait_until(lambda: not runner.running("job-1"))
    assert starts["count"] == 1


async def test_a_finished_name_can_be_scheduled_again() -> None:
    runner = AsyncioJobRunner()
    runs = {"count": 0}

    async def job() -> None:
        runs["count"] += 1

    runner.schedule("job-1", job)
    await wait_until(lambda: runs["count"] == 1 and not runner.running("job-1"))
    runner.schedule("job-1", job)
    await wait_until(lambda: runs["count"] == 2)


async def test_a_failing_job_is_contained_and_untracked() -> None:
    runner = AsyncioJobRunner()

    async def job() -> None:
        raise RuntimeError("job blew up")

    runner.schedule("job-1", job)
    await wait_until(lambda: not runner.running("job-1"))


async def test_stop_cancels_running_jobs() -> None:
    runner = AsyncioJobRunner()
    started = asyncio.Event()

    async def job() -> None:
        started.set()
        await asyncio.Event().wait()

    runner.schedule("job-1", job)
    await asyncio.wait_for(started.wait(), timeout=2)
    await runner.stop()
    assert not runner.running("job-1")


async def test_running_is_false_for_unknown_names() -> None:
    assert not AsyncioJobRunner().running("nope")
