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


def _content_gap_escalation(**overrides) -> dict:
    esc = {
        "id": 42,
        "decision_type": "content_gap",
        "summary": "klijent pita koliko kosta bojenje",
        "details": {
            "gap_type": "service",
            "name": "bojenje",
            "source_bot_id": "frizer-1",
            "repeat_count": 1,
        },
        "risk_level": "info",
    }
    esc.update(overrides)
    return esc


@pytest.mark.asyncio
async def test_process_content_gap_notifies_owner_and_marks_notified():
    from src.crews.godfather.weekly_review import _process_content_gap

    app = {"db_cfg": MagicMock()}
    escalation = _content_gap_escalation()

    with (
        patch(
            "src.crews.godfather.weekly_review._validate_content_gap",
            return_value={"verdict": "risk", "reasons": ["nedostaje cena"]},
        ),
        patch(
            "src.crews.godfather.weekly_review.notify_owner_proposal",
            AsyncMock(return_value=True),
        ) as mock_notify,
        patch(
            "src.crews.godfather.weekly_review.mark_proposal_notified",
            AsyncMock(),
        ) as mock_mark,
    ):
        await _process_content_gap(app, escalation)

    mock_notify.assert_awaited_once()
    assert mock_notify.await_args.args[1] == 42
    assert mock_notify.await_args.args[3] == "risk"
    assert mock_notify.await_args.args[4] == ["nedostaje cena"]
    proposal = mock_notify.await_args.args[2]
    assert proposal.gap_type == "service"
    assert proposal.suggestion["name"] == "bojenje"
    assert proposal.suggestion["repeat_count"] == 1
    mock_mark.assert_awaited_once()
    assert mock_mark.await_args.args[1] == 42
    assert mock_mark.await_args.args[2] == "risk"


@pytest.mark.asyncio
async def test_process_content_gap_skips_already_notified():
    from src.crews.godfather.weekly_review import _process_content_gap

    app = {"db_cfg": MagicMock()}
    escalation = _content_gap_escalation(
        details={
            "gap_type": "service",
            "name": "bojenje",
            "source_bot_id": "frizer-1",
            "notified": True,
        }
    )

    with (
        patch(
            "src.crews.godfather.weekly_review._validate_content_gap",
            return_value={"verdict": "recommended", "reasons": []},
        ) as mock_validate,
        patch(
            "src.crews.godfather.weekly_review.notify_owner_proposal",
            AsyncMock(return_value=True),
        ) as mock_notify,
        patch(
            "src.crews.godfather.weekly_review.mark_proposal_notified",
            AsyncMock(),
        ) as mock_mark,
    ):
        await _process_content_gap(app, escalation)

    mock_validate.assert_not_called()
    mock_notify.assert_not_awaited()
    mock_mark.assert_not_awaited()


@pytest.mark.asyncio
async def test_process_content_gap_does_not_mark_when_notify_failed():
    from src.crews.godfather.weekly_review import _process_content_gap

    app = {"db_cfg": MagicMock()}
    escalation = _content_gap_escalation()

    with (
        patch(
            "src.crews.godfather.weekly_review._validate_content_gap",
            return_value={"verdict": "risk", "reasons": []},
        ),
        patch(
            "src.crews.godfather.weekly_review.notify_owner_proposal",
            AsyncMock(return_value=False),
        ) as mock_notify,
        patch(
            "src.crews.godfather.weekly_review.mark_proposal_notified",
            AsyncMock(),
        ) as mock_mark,
    ):
        await _process_content_gap(app, escalation)

    mock_notify.assert_awaited_once()
    mock_mark.assert_not_awaited()


@pytest.mark.asyncio
async def test_godfather_ai_loop_routes_content_gap_away_from_strategist():
    app = {"db_cfg": MagicMock()}
    sleep_count = 0

    async def controlled_sleep(delay):
        nonlocal sleep_count
        sleep_count += 1
        if sleep_count >= 2:
            raise asyncio.CancelledError()

    cb_mock = MagicMock()
    cb_mock.status.return_value = {"state": "closed", "reason": ""}
    cost_tracker_mock = AsyncMock()
    orchestrator_mock = AsyncMock()

    with (
        patch("src.crews.godfather.weekly_review.asyncio.sleep", controlled_sleep),
        patch(
            "src.crews.godfather.weekly_review.get_pending_escalations",
            return_value=[_content_gap_escalation()],
        ),
        patch(
            "src.crews.godfather.weekly_review.analyze_escalation",
            new_callable=AsyncMock,
        ) as mock_strategist,
        patch(
            "src.crews.godfather.weekly_review._process_content_gap",
            new_callable=AsyncMock,
        ) as mock_process,
        patch("src.crews.godfather.weekly_review.Orchestrator", return_value=orchestrator_mock),
        patch("src.crews.godfather.weekly_review.CostTracker", return_value=cost_tracker_mock),
        patch("src.crews.godfather.weekly_review.CircuitBreaker", return_value=cb_mock),
    ):
        task = asyncio.create_task(godfather_ai_loop(app))
        await asyncio.wait([task])

    mock_strategist.assert_not_awaited()
    mock_process.assert_awaited_once()
    assert mock_process.await_args.args[1]["id"] == 42
    orchestrator_mock.approve.assert_not_called()
    orchestrator_mock.reject.assert_not_called()
    orchestrator_mock.need_human.assert_not_called()
