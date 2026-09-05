# tests/unit/test_scheduler_primitives.py
import asyncio
import pytest
from src.father.scheduler import run_every_minutes, run_hourly

def test_run_every_minutes_fires_after_interval(monkeypatch):
    # Save the real asyncio.sleep before patching so we can yield inside the
    # patched version (returning immediately without yield means the scheduler
    # tight-loops and the event loop never sees the cancel).
    _real_sleep = asyncio.sleep

    async def quick_sleep(_secs):
        await _real_sleep(0)  # yield to event loop without real delay
    monkeypatch.setattr("src.father.scheduler.asyncio.sleep", quick_sleep)

    async def scenario():
        counter = []
        async def job():
            counter.append(1)
        task = asyncio.create_task(run_every_minutes(1, job))
        await _real_sleep(0.05)  # give the loop a tick using the REAL sleep
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        return counter
    counter = asyncio.run(scenario())
    assert len(counter) >= 1, "run_every_minutes should invoke the job after the interval"

def test_run_hourly_lower_bound():
    # run_hourly must not fire within the first minute (waits for next :00)
    async def scenario():
        counter = []
        async def job():
            counter.append(1)
        task = asyncio.create_task(run_hourly(job))
        await asyncio.sleep(1.0)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        return counter
    counter = asyncio.run(scenario())
    assert len(counter) == 0, "run_hourly must not fire within first minute"