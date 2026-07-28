from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.crews.godfather.weekly_review import godfather_ai_loop


@pytest.mark.asyncio
async def test_loop_checks_pending():
    app = {"db_cfg": MagicMock()}
    sleep_count = 0

    async def controlled_sleep(delay):
        nonlocal sleep_count
        sleep_count += 1
        if sleep_count >= 2:
            raise asyncio.CancelledError()
        await asyncio.sleep(0)

    with (
        patch("src.crews.godfather.weekly_review.asyncio.sleep", controlled_sleep),
        patch("src.crews.godfather.weekly_review.get_pending_escalations", return_value=[]),
        patch("src.crews.godfather.weekly_review.analyze_escalation", new_callable=AsyncMock),
        patch("src.crews.godfather.weekly_review.Orchestrator"),
        patch("src.crews.godfather.weekly_review.CostTracker"),
        patch("src.crews.godfather.weekly_review.CircuitBreaker"),
    ):
        task = asyncio.create_task(godfather_ai_loop(app))
        await asyncio.wait([task])

    assert sleep_count >= 1
    assert "_circuit_breaker" in app
