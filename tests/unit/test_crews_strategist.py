from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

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
    mock_llm.generate.return_value = json.dumps({
        "decision": "approved",
        "summary": "Dodaj group_booking u template",
        "analysis": "Tri frizer bota traze istu funkcionalnost",
        "solution": "Dodati max_group_size parametar u template",
        "alternatives": ["Ignorisi", "Pitaj vlasnike"],
        "risks": ["Malo povecanje kompleksnosti"],
        "impact": "12 botova bi koristilo",
        "cost_estimate": "2h implementacije",
    })

    with patch("src.crews.godfather.strategist_crew.godfather_get_llm", return_value=mock_llm):
        result = await analyze_escalation(escalation)

    assert isinstance(result, StrategistDecision)
    assert result.decision == "approved"
    assert len(result.risks) > 0
