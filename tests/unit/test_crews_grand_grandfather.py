from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest

from src.crews.godfather.grand_grandfather import run_weekly_review
from src.crews.models import WeeklyReview


@pytest.mark.asyncio
async def test_weekly_review_returns_review():
    decisions = [
        {"decision_type": "feature_request", "status": "approved", "summary": "Dodaj group_booking"},
        {"decision_type": "safety", "status": "rejected", "summary": "Preagresivna kampanja"},
    ]
    mock_llm = MagicMock()
    mock_llm.generate.return_value = json.dumps({
        "week_start": "2026-07-28",
        "total_decisions": 2,
        "approved": 1,
        "vetoed": 0,
        "summary": "Jedna odluka odbijena",
        "concerns": ["Nema brige"],
    })

    with patch("src.crews.godfather.grand_grandfather.godfather_get_llm", return_value=mock_llm):
        result = await run_weekly_review(decisions)

    assert isinstance(result, WeeklyReview)
    assert result.total_decisions == 2
