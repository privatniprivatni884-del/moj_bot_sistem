from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.crews.godfather.strategist_crew import analyze_escalation
from src.crews.models import StrategistDecision


@pytest.mark.asyncio
async def test_analyze_escalation_returns_decision():
    escalation = {
        "id": 1,
        "decision_type": "feature_request",
        "summary": "3 bota traze group_booking",
        "risk_level": "warning",
    }
    mock_llm = MagicMock()
    mock_llm.generate = AsyncMock()
    mock_llm.generate.return_value = json.dumps(
        {
            "decision": "approved",
            "summary": "Dodaj group_booking u template",
            "analysis": "Tri frizer bota traze istu funkcionalnost",
            "solution": "Dodati max_group_size parametar u template",
            "alternatives": ["Ignorisi", "Pitaj vlasnike"],
            "risks": ["Malo povecanje kompleksnosti"],
            "impact": "12 botova bi koristilo",
            "cost_estimate": "2h implementacije",
        }
    )

    with patch("src.crews.godfather.strategist_crew.godfather_get_llm", return_value=mock_llm):
        result = await analyze_escalation(escalation)

    assert isinstance(result, StrategistDecision)
    assert result.decision == "approved"
    assert len(result.risks) > 0


@pytest.mark.asyncio
async def test_analyze_escalation_with_cost_tracker():
    escalation = {
        "id": 1,
        "decision_type": "feature_request",
        "summary": "Test",
        "risk_level": "info",
    }
    mock_llm = MagicMock()
    mock_llm.generate = AsyncMock()
    mock_llm.generate.return_value = json.dumps(
        {
            "decision": "approved",
            "summary": "OK",
            "analysis": "Test",
            "solution": "Test",
            "alternatives": [],
            "risks": [],
            "impact": "Nepoznat",
            "cost_estimate": "?",
        }
    )
    mock_llm.last_usage = MagicMock(prompt_tokens=100, completion_tokens=50)
    mock_llm.model = "llama3-70b-8192"
    cost_tracker = AsyncMock()

    with (
        patch("src.crews.godfather.strategist_crew.godfather_get_llm", return_value=mock_llm),
        patch("src.crews.godfather.strategist_crew.estimate_cost", return_value=0.0001),
    ):
        result = await analyze_escalation(escalation, cost_tracker=cost_tracker)

    assert result.decision == "approved"
    cost_tracker.log_call.assert_awaited_once_with(
        agent_role="strategist",
        model="llama3-70b-8192",
        input_tokens=100,
        output_tokens=50,
        cost=0.0001,
        duration_ms=0,
    )


@pytest.mark.asyncio
async def test_analyze_escalation_llm_error():
    escalation = {"id": 1, "decision_type": "test", "summary": "Test", "risk_level": "info"}
    mock_llm = MagicMock()
    mock_llm.generate = AsyncMock(side_effect=Exception("LLM down"))

    with patch("src.crews.godfather.strategist_crew.godfather_get_llm", return_value=mock_llm):
        result = await analyze_escalation(escalation)

    assert isinstance(result, StrategistDecision)
    assert result.decision == "need_human"


@pytest.mark.asyncio
async def test_analyze_escalation_invalid_json():
    escalation = {"id": 1, "decision_type": "test", "summary": "Test", "risk_level": "info"}
    mock_llm = MagicMock()
    mock_llm.generate = AsyncMock(return_value="not json")

    with patch("src.crews.godfather.strategist_crew.godfather_get_llm", return_value=mock_llm):
        result = await analyze_escalation(escalation)

    assert result.decision == "need_human"


@pytest.mark.asyncio
async def test_analyze_escalation_rejected_decision():
    escalation = {"id": 1, "decision_type": "test", "summary": "Test", "risk_level": "info"}
    mock_llm = MagicMock()
    mock_llm.generate = AsyncMock()
    mock_llm.generate.return_value = json.dumps(
        {
            "decision": "rejected",
            "summary": "Odbijeno",
            "analysis": "Rizik prevelik",
            "solution": "Pitati coveka",
            "alternatives": [],
            "risks": ["Veliki rizik"],
            "impact": "Nepoznat",
            "cost_estimate": "?",
        }
    )

    with patch("src.crews.godfather.strategist_crew.godfather_get_llm", return_value=mock_llm):
        result = await analyze_escalation(escalation)

    assert result.decision == "rejected"
