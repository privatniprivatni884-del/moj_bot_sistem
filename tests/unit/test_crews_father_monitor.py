from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.crews.father.monitor import ai_monitor_loop
from src.crews.models import MentorInsight


@pytest.mark.asyncio
async def test_monitor_loop_runs_analysis():
    app = {"db_cfg": MagicMock()}
    sleep_count = 0

    async def controlled_sleep(delay):
        nonlocal sleep_count
        sleep_count += 1
        if sleep_count >= 2:
            raise asyncio.CancelledError()
        await asyncio.sleep(0)

    insight = MentorInsight(action="nothing", message="OK")

    with (
        patch("src.crews.father.monitor.asyncio.sleep", controlled_sleep),
        patch("src.crews.father.monitor.get_owners_with_changes", return_value=[]),
        patch("src.crews.father.monitor.get_clients_with_changes", return_value=[]),
        patch("src.crews.father.monitor.analyze_owner", return_value=insight),
        patch("src.crews.father.monitor.analyze_clients", return_value=insight),
        patch("src.crews.father.monitor.save_insight", new_callable=AsyncMock),
        patch("src.crews.father.monitor.EscalationManager"),
    ):
        task = asyncio.create_task(ai_monitor_loop(app))
        await asyncio.wait([task])

    assert sleep_count >= 1
