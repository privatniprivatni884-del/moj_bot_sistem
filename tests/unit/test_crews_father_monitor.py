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


@pytest.mark.asyncio
async def test_ai_monitor_loop_escalates_owner():
    app = {"db_cfg": MagicMock()}
    sleep_count = 0

    async def controlled_sleep(delay):
        nonlocal sleep_count
        sleep_count += 1
        if sleep_count >= 2:
            raise asyncio.CancelledError()

    insight = MentorInsight(action="escalate", message="test", severity="warning")
    manager_mock = MagicMock()
    manager_mock.push = AsyncMock()

    with (
        patch("src.crews.father.monitor.asyncio.sleep", controlled_sleep),
        patch(
            "src.crews.father.monitor.get_owners_with_changes",
            return_value=[{"bot_id": "frizer-e276ed25", "id": 1, "business_name": "Test"}],
        ),
        patch("src.crews.father.monitor.analyze_owner", return_value=insight),
        patch("src.crews.father.monitor.get_clients_with_changes", return_value=[]),
        patch("src.crews.father.monitor.analyze_clients"),
        patch("src.crews.father.monitor.save_insight", new_callable=AsyncMock),
        patch("src.crews.father.monitor.EscalationManager", return_value=manager_mock),
    ):
        task = asyncio.create_task(ai_monitor_loop(app))
        await asyncio.wait([task])

    manager_mock.push.assert_called_once()


@pytest.mark.asyncio
async def test_ai_monitor_loop_saves_owner_insight():
    app = {"db_cfg": MagicMock()}
    sleep_count = 0

    async def controlled_sleep(delay):
        nonlocal sleep_count
        sleep_count += 1
        if sleep_count >= 2:
            raise asyncio.CancelledError()

    insight = MentorInsight(action="ask_owner", message="test", severity="info")
    manager_mock = MagicMock()
    manager_mock.should_escalate.return_value = False
    save_mock = AsyncMock()

    with (
        patch("src.crews.father.monitor.asyncio.sleep", controlled_sleep),
        patch(
            "src.crews.father.monitor.get_owners_with_changes",
            return_value=[{"bot_id": "frizer-e276ed25", "id": 1, "business_name": "Test"}],
        ),
        patch("src.crews.father.monitor.analyze_owner", return_value=insight),
        patch("src.crews.father.monitor.get_clients_with_changes", return_value=[]),
        patch("src.crews.father.monitor.analyze_clients"),
        patch("src.crews.father.monitor.save_insight", new=save_mock),
        patch("src.crews.father.monitor.EscalationManager", return_value=manager_mock),
    ):
        task = asyncio.create_task(ai_monitor_loop(app))
        await asyncio.wait([task])

    save_mock.assert_called_once()


@pytest.mark.asyncio
async def test_ai_monitor_loop_analyzes_clients():
    app = {"db_cfg": MagicMock()}
    sleep_count = 0

    async def controlled_sleep(delay):
        nonlocal sleep_count
        sleep_count += 1
        if sleep_count >= 2:
            raise asyncio.CancelledError()

    from src.crews.models import ClientInsight

    client_insight = ClientInsight(action="alert_client", message="test", client_name="Marko")
    manager_mock = MagicMock()
    save_mock = AsyncMock()

    with (
        patch("src.crews.father.monitor.asyncio.sleep", controlled_sleep),
        patch("src.crews.father.monitor.get_owners_with_changes", return_value=[]),
        patch("src.crews.father.monitor.analyze_owner"),
        patch(
            "src.crews.father.monitor.get_clients_with_changes",
            return_value=[{"bot_id": "frizer-e276ed25", "client_name": "Marko", "cancellations": 2, "no_shows": 0}],
        ),
        patch("src.crews.father.monitor.analyze_clients", return_value=client_insight),
        patch("src.crews.father.monitor.save_insight", new=save_mock),
        patch("src.crews.father.monitor.EscalationManager", return_value=manager_mock),
    ):
        task = asyncio.create_task(ai_monitor_loop(app))
        await asyncio.wait([task])

    save_mock.assert_called_once()
