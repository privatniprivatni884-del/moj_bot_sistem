from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.crews.godfather.grand_grandfather import (
    run_weekly_review,
    run_weekly_review_if_due,
)
from src.crews.models import WeeklyReview


@pytest.mark.asyncio
async def test_weekly_review_returns_review():
    decisions = [
        {
            "decision_type": "feature_request",
            "status": "approved",
            "summary": "Dodaj group_booking",
        },
        {"decision_type": "safety", "status": "rejected", "summary": "Preagresivna kampanja"},
    ]
    mock_llm = MagicMock()
    mock_llm.generate = AsyncMock()
    mock_llm.generate.return_value = json.dumps(
        {
            "week_start": "2026-07-28",
            "total_decisions": 2,
            "approved": 1,
            "vetoed": 0,
            "summary": "Jedna odluka odbijena",
            "concerns": ["Nema brige"],
        }
    )

    with patch("src.crews.godfather.grand_grandfather.godfather_get_llm", return_value=mock_llm):
        result = await run_weekly_review(decisions)

    assert isinstance(result, WeeklyReview)
    assert result.total_decisions == 2


@pytest.mark.asyncio
async def test_weekly_review_with_cost_tracker():
    decisions = [
        {"decision_type": "feature_request", "status": "approved", "summary": "Dodaj dark mode"},
    ]
    mock_usage = MagicMock()
    mock_usage.prompt_tokens = 100
    mock_usage.completion_tokens = 50
    mock_llm = MagicMock()
    mock_llm.generate = AsyncMock()
    mock_llm.generate.return_value = json.dumps(
        {
            "week_start": "2026-07-28",
            "total_decisions": 1,
            "approved": 1,
            "vetoed": 0,
            "summary": "Ok",
            "concerns": [],
        }
    )
    mock_llm.last_usage = mock_usage
    mock_llm.model = "llama3-70b-8192"

    cost_tracker = AsyncMock()

    with patch("src.crews.godfather.grand_grandfather.godfather_get_llm", return_value=mock_llm):
        result = await run_weekly_review(decisions, cost_tracker=cost_tracker)

    assert isinstance(result, WeeklyReview)
    cost_tracker.log_call.assert_awaited_once_with(
        agent_role="grand_grandfather",
        model="llama3-70b-8192",
        input_tokens=100,
        output_tokens=50,
        cost=100 * 0.59 / 1_000_000 + 50 * 0.79 / 1_000_000,
        duration_ms=0,
    )


@pytest.mark.asyncio
async def test_weekly_review_if_due_already_run():
    db_cfg = MagicMock()
    with patch(
        "src.crews.godfather.grand_grandfather.has_weekly_review_run_this_week",
        new_callable=AsyncMock,
        return_value=True,
    ):
        result = await run_weekly_review_if_due(db_cfg)

    assert result is None


@pytest.mark.asyncio
async def test_weekly_review_if_due_triggers_review():
    db_cfg = MagicMock()
    decisions = [
        {"decision_type": "feature_request", "status": "approved", "summary": "Dodaj dark mode"},
    ]
    with (
        patch(
            "src.crews.godfather.grand_grandfather.has_weekly_review_run_this_week",
            new_callable=AsyncMock,
            return_value=False,
        ),
        patch(
            "src.crews.godfather.grand_grandfather.get_decisions_for_weekly_review",
            new_callable=AsyncMock,
            return_value=decisions,
        ),
        patch(
            "src.crews.godfather.grand_grandfather.run_weekly_review",
            new_callable=AsyncMock,
        ) as mock_run,
        patch(
            "src.crews.godfather.grand_grandfather._store_weekly_review",
            new_callable=AsyncMock,
        ),
    ):
        await run_weekly_review_if_due(db_cfg)

    mock_run.assert_awaited_once()
