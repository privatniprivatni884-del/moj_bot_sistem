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


@pytest.mark.asyncio
async def test_godfather_ai_loop_skips_when_circuit_open():
    app = {"db_cfg": MagicMock()}
    sleep_count = 0

    async def controlled_sleep(delay):
        nonlocal sleep_count
        sleep_count += 1
        if sleep_count >= 2:
            raise asyncio.CancelledError()

    cb_mock = MagicMock()
    cb_mock.status.return_value = {"state": "open", "reason": "test"}
    cost_tracker_mock = AsyncMock()
    orchestrator_mock = AsyncMock()

    with (
        patch("src.crews.godfather.weekly_review.asyncio.sleep", controlled_sleep),
        patch("src.crews.godfather.weekly_review.get_pending_escalations", return_value=[]),
        patch("src.crews.godfather.weekly_review.analyze_escalation", new_callable=AsyncMock),
        patch("src.crews.godfather.weekly_review.Orchestrator", return_value=orchestrator_mock),
        patch("src.crews.godfather.weekly_review.CostTracker", return_value=cost_tracker_mock),
        patch("src.crews.godfather.weekly_review.CircuitBreaker", return_value=cb_mock),
    ):
        task = asyncio.create_task(godfather_ai_loop(app))
        await asyncio.wait([task])

    assert sleep_count >= 1
    assert app["_circuit_breaker"] is cb_mock
    orchestrator_mock.approve.assert_not_called()
    orchestrator_mock.reject.assert_not_called()
    orchestrator_mock.need_human.assert_not_called()


@pytest.mark.asyncio
async def test_godfather_ai_loop_approves_escalation():
    app = {"db_cfg": MagicMock()}
    sleep_count = 0

    async def controlled_sleep(delay):
        nonlocal sleep_count
        sleep_count += 1
        if sleep_count >= 2:
            raise asyncio.CancelledError()

    from src.crews.models import StrategistDecision

    decision = StrategistDecision(
        decision="approved",
        summary="test summary",
        analysis="test analysis",
        solution="test solution",
        alternatives=[],
        risks=[],
        impact="test impact",
        cost_estimate="0",
    )

    cb_mock = MagicMock()
    cb_mock.status.return_value = {"state": "closed", "reason": ""}
    cost_tracker_mock = AsyncMock()
    orchestrator_mock = AsyncMock()

    with (
        patch("src.crews.godfather.weekly_review.asyncio.sleep", controlled_sleep),
        patch(
            "src.crews.godfather.weekly_review.get_pending_escalations", return_value=[{"id": 1}]
        ),
        patch(
            "src.crews.godfather.weekly_review.analyze_escalation",
            new_callable=AsyncMock,
            return_value=decision,
        ),
        patch("src.crews.godfather.weekly_review.Orchestrator", return_value=orchestrator_mock),
        patch("src.crews.godfather.weekly_review.CostTracker", return_value=cost_tracker_mock),
        patch("src.crews.godfather.weekly_review.CircuitBreaker", return_value=cb_mock),
    ):
        task = asyncio.create_task(godfather_ai_loop(app))
        await asyncio.wait([task])

    orchestrator_mock.approve.assert_called_once()
    orchestrator_mock.reject.assert_not_called()
    orchestrator_mock.need_human.assert_not_called()


@pytest.mark.asyncio
async def test_godfather_ai_loop_rejects_escalation():
    app = {"db_cfg": MagicMock()}
    sleep_count = 0

    async def controlled_sleep(delay):
        nonlocal sleep_count
        sleep_count += 1
        if sleep_count >= 2:
            raise asyncio.CancelledError()

    from src.crews.models import StrategistDecision

    decision = StrategistDecision(
        decision="rejected",
        summary="test summary",
        analysis="test analysis",
        solution="test solution",
        alternatives=[],
        risks=[],
        impact="test impact",
        cost_estimate="0",
    )

    cb_mock = MagicMock()
    cb_mock.status.return_value = {"state": "closed", "reason": ""}
    cost_tracker_mock = AsyncMock()
    orchestrator_mock = AsyncMock()

    with (
        patch("src.crews.godfather.weekly_review.asyncio.sleep", controlled_sleep),
        patch(
            "src.crews.godfather.weekly_review.get_pending_escalations", return_value=[{"id": 1}]
        ),
        patch(
            "src.crews.godfather.weekly_review.analyze_escalation",
            new_callable=AsyncMock,
            return_value=decision,
        ),
        patch("src.crews.godfather.weekly_review.Orchestrator", return_value=orchestrator_mock),
        patch("src.crews.godfather.weekly_review.CostTracker", return_value=cost_tracker_mock),
        patch("src.crews.godfather.weekly_review.CircuitBreaker", return_value=cb_mock),
    ):
        task = asyncio.create_task(godfather_ai_loop(app))
        await asyncio.wait([task])

    orchestrator_mock.reject.assert_called_once()
    orchestrator_mock.approve.assert_not_called()
    orchestrator_mock.need_human.assert_not_called()


@pytest.mark.asyncio
async def test_godfather_ai_loop_needs_human():
    app = {"db_cfg": MagicMock()}
    sleep_count = 0

    async def controlled_sleep(delay):
        nonlocal sleep_count
        sleep_count += 1
        if sleep_count >= 2:
            raise asyncio.CancelledError()

    from src.crews.models import StrategistDecision

    decision = StrategistDecision(
        decision="need_human",
        summary="test summary",
        analysis="test analysis",
        solution="test solution",
        alternatives=[],
        risks=[],
        impact="test impact",
        cost_estimate="0",
    )

    cb_mock = MagicMock()
    cb_mock.status.return_value = {"state": "closed", "reason": ""}
    cost_tracker_mock = AsyncMock()
    orchestrator_mock = AsyncMock()

    with (
        patch("src.crews.godfather.weekly_review.asyncio.sleep", controlled_sleep),
        patch(
            "src.crews.godfather.weekly_review.get_pending_escalations", return_value=[{"id": 1}]
        ),
        patch(
            "src.crews.godfather.weekly_review.analyze_escalation",
            new_callable=AsyncMock,
            return_value=decision,
        ),
        patch("src.crews.godfather.weekly_review.Orchestrator", return_value=orchestrator_mock),
        patch("src.crews.godfather.weekly_review.CostTracker", return_value=cost_tracker_mock),
        patch("src.crews.godfather.weekly_review.CircuitBreaker", return_value=cb_mock),
    ):
        task = asyncio.create_task(godfather_ai_loop(app))
        await asyncio.wait([task])

    orchestrator_mock.need_human.assert_called_once()
    orchestrator_mock.approve.assert_not_called()
    orchestrator_mock.reject.assert_not_called()
