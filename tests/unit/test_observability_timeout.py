from __future__ import annotations

import asyncio
import time

import pytest

from src.father.observability.timeout import DeadlineContext, DeadlineExceeded, asyncio_timeout


def test_remaining_positive_within_deadline():
    dc = DeadlineContext(time.time() + 10)
    assert dc.remaining > 0
    assert dc.remaining <= 10


def test_remaining_zero_after_deadline():
    dc = DeadlineContext(time.time() - 1)
    assert dc.remaining == 0


def test_check_raises_after_deadline():
    dc = DeadlineContext(time.time() - 1)
    with pytest.raises(DeadlineExceeded):
        dc.check()


def test_check_passes_before_deadline():
    dc = DeadlineContext(time.time() + 5)
    dc.check()  # no raise


def test_child_reserves_margin():
    dc = DeadlineContext(time.time() + 10)
    child = dc.child(margin=2.0)
    assert child.deadline <= dc.deadline
    assert dc.deadline - child.deadline >= 2.0


@pytest.mark.asyncio
async def test_asyncio_timeout_raises_when_slow():
    dc = DeadlineContext(time.time() + 0.05)
    with pytest.raises(DeadlineExceeded):
        async with asyncio_timeout(dc):
            await asyncio.sleep(1)
